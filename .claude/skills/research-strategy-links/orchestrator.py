"""Multi-pass Codex orchestrator for strategy resource collection.

Reusable across strategy topics (swing, hunter, emotional, statistical, ...).
Each pass excludes URLs already collected in prior passes, accumulating to
the master markdown file at .claude/docs/research/<topic>_strategy_links.md.

Usage:
    py -X utf8 .claude/skills/research-strategy-links/orchestrator.py <topic> [--passes N]
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SKILL_DIR = Path(__file__).parent
PROJECT_ROOT = SKILL_DIR.parent.parent.parent
TOPIC_DIR = SKILL_DIR / "topics"
OUTPUT_DIR = PROJECT_ROOT / ".claude" / "docs" / "research"
TEMP_DIR = PROJECT_ROOT / "temp"
MODEL = "gpt-5.4-mini"
DEFAULT_PASSES = 4
TIMEOUT_PER_PASS_SEC = 900


PROMPT_TEMPLATE = """You are a web research crawler for {topic_label} trading strategies. Stream resources to stdout as pipe-delimited lines.

HARD CONSTRAINTS:
1. Do not write any files. Output ONLY to stdout.
2. Avoid these {n_excluded} already-collected URLs (DO NOT REPEAT):
{exclusion_list}

OUTPUT FORMAT (one line per resource, no preamble):
TITLE | URL | SOURCE_TYPE | STRATEGY_CATEGORY | ONE_LINE_SUMMARY

{topic_context}

TARGET: At least 100 new unique URLs in this pass. If you exhaust common sources, expand to:
- Foreign language sources (Korean, Japanese, Chinese trading blogs)
- Historical papers (1990s-2000s academic finance)
- Less-common venues: SSRN unread papers, RePEc, Princeton finance archives, JSTOR

DO NOT summarize, do not synthesize, do not write meta-commentary. Just stream URL+metadata lines.

GO.
"""


def load_topic_context(topic: str) -> str:
    """Load topic-specific context from topics/<topic>.md."""
    path = TOPIC_DIR / f"{topic}.md"
    if not path.exists():
        avail = sorted(p.stem for p in TOPIC_DIR.glob("*.md"))
        sys.stderr.write(
            f"[error] Topic file not found: {path}\n"
            f"[error] Available topics: {avail}\n"
            f"[error] Create {path} with strategy_areas / source_types sections.\n"
        )
        sys.exit(2)
    return path.read_text(encoding="utf-8")


def extract_urls(md_path: Path) -> set[str]:
    """Extract unique URLs from master markdown file."""
    if not md_path.exists():
        return set()
    text = md_path.read_text(encoding="utf-8", errors="ignore")
    return set(re.findall(r"https?://[^\s|)\"']+", text))


def build_prompt(topic_label: str, topic_context: str, excluded_urls: set[str]) -> str:
    excluded = sorted(excluded_urls)
    return PROMPT_TEMPLATE.format(
        topic_label=topic_label,
        topic_context=topic_context,
        n_excluded=len(excluded),
        exclusion_list="\n".join(f"- {u}" for u in excluded),
    )


def run_codex(prompt: str, pass_n: int, topic: str) -> tuple[int, str, str]:
    """Run codex exec, return (exit, stdout, stderr)."""
    prompt_file = TEMP_DIR / f"codex_{topic}_pass_{pass_n}_prompt.txt"
    out_file = TEMP_DIR / f"codex_{topic}_pass_{pass_n}_output.txt"
    err_file = TEMP_DIR / f"codex_{topic}_pass_{pass_n}_stderr.txt"
    TEMP_DIR.mkdir(exist_ok=True)
    prompt_file.write_text(prompt, encoding="utf-8")

    cmd = (
        f"codex exec --skip-git-repo-check --model {MODEL} "
        f"--sandbox workspace-write --full-auto -"
    )
    with open(prompt_file, "r", encoding="utf-8") as stdin_f, \
         open(out_file, "w", encoding="utf-8") as out_f, \
         open(err_file, "w", encoding="utf-8") as err_f:
        proc = subprocess.run(
            cmd, stdin=stdin_f, stdout=out_f, stderr=err_f,
            cwd=PROJECT_ROOT, timeout=TIMEOUT_PER_PASS_SEC, shell=True,
        )
    return (
        proc.returncode,
        out_file.read_text(encoding="utf-8", errors="ignore"),
        err_file.read_text(encoding="utf-8", errors="ignore"),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Multi-pass Codex strategy link crawler")
    parser.add_argument("topic", help="Topic name (matches topics/<topic>.md)")
    parser.add_argument("--passes", type=int, default=DEFAULT_PASSES,
                        help=f"Number of Codex passes (default {DEFAULT_PASSES})")
    parser.add_argument("--master", type=Path, default=None,
                        help="Override master output file (default: .claude/docs/research/<topic>_strategy_links.md)")
    args = parser.parse_args()

    topic_label = args.topic
    topic_context = load_topic_context(topic_label)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    master_file = args.master or (OUTPUT_DIR / f"{topic_label}_strategy_links.md")

    ts_start = datetime.now()
    print(f"[multi-pass] topic={topic_label} passes={args.passes} start={ts_start.isoformat()}", flush=True)
    print(f"[multi-pass] master={master_file}", flush=True)

    initial_urls = extract_urls(master_file)
    print(f"[multi-pass] Initial unique URLs in master: {len(initial_urls)}", flush=True)

    all_urls: set[str] = set(initial_urls)
    pass_results: list[dict] = []

    if not master_file.exists():
        master_file.write_text(
            f"# {topic_label.title()} Trading Resources — Multi-pass Codex Crawl\n"
            f"Generated: {ts_start.isoformat()}\n"
            f"Tool: codex exec --model {MODEL}\n\n",
            encoding="utf-8",
        )

    for pass_n in range(1, args.passes + 1):
        t0 = datetime.now()
        prompt = build_prompt(topic_label, topic_context, all_urls)
        print(f"[multi-pass] Pass {pass_n}/{args.passes}: excluding {len(all_urls)} known URLs", flush=True)
        try:
            exit_code, out_text, err_text = run_codex(prompt, pass_n, topic_label)
        except subprocess.TimeoutExpired:
            print(f"[multi-pass] Pass {pass_n} timeout — skipping", flush=True)
            continue

        new_urls = set(re.findall(r"https?://[^\s|)\"']+", out_text)) - all_urls
        dt = (datetime.now() - t0).total_seconds()
        print(f"[multi-pass] Pass {pass_n}: exit={exit_code} new_urls={len(new_urls)} elapsed={dt:.1f}s", flush=True)

        if new_urls:
            with open(master_file, "a", encoding="utf-8") as f:
                f.write(f"\n\n## Pass {pass_n} ({len(new_urls)} new URLs, {datetime.now().isoformat()})\n")
                f.write(out_text)
            all_urls.update(new_urls)

        pass_results.append({"pass": pass_n, "exit": exit_code, "new": len(new_urls), "elapsed_s": dt})

    ts_end = datetime.now()
    total_dt = (ts_end - ts_start).total_seconds()
    print(f"\n[multi-pass] DONE topic={topic_label} elapsed={total_dt:.1f}s", flush=True)
    print(f"[multi-pass] URLs: start={len(initial_urls)} end={len(all_urls)} added={len(all_urls) - len(initial_urls)}", flush=True)
    for r in pass_results:
        print(f"  Pass {r['pass']}: +{r['new']} URLs in {r['elapsed_s']:.1f}s (exit {r['exit']})", flush=True)
    print(f"[multi-pass] Master file: {master_file}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
