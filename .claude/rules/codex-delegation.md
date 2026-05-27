# Codex Delegation Rule

**Codex CLI is your highly capable supporter.**

## Context Management (CRITICAL)

**컨텍스트 소비를 의식해서 Codex를 사용하세요.**  
출력이 커질 것으로 예상되는 경우에는 **서브 에이전트 경유를 권장**합니다.

| 상황 | 권장 방법 |
|------|-----------|
| 짧은 질문 · 짧은 답변 | 직접 호출 OK |
| 상세한 설계 상담 | 서브 에이전트 경유 |
| 디버깅 분석 | 서브 에이전트 경유 |
| 여러 개의 질문이 있는 경우 | 서브 에이전트 경유 |

```
┌──────────────────────────────────────────────────────────┐
│  Main Claude Code                                        │
│  → 짧은 질문이면 직접 호출하면 됨                             │
│  → 출력이 클 것으로 예상되면 서브 에이전트 경유                   │
│                                                          │
│  ┌────────────────────────────────────────────────────┐ │
│  │  Subagent (general-purpose)                         │ │
│  │  → Calls Codex CLI                                  │ │
│  │  → Processes full response                          │ │
│  │  → Returns key insights only                        │ │
│  └────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────┘
```

## About Codex

Codex CLI is an AI with exceptional reasoning and task completion abilities.
Think of it as a trusted senior expert you can always consult.

**When facing difficult decisions → Delegate to subagent → Subagent consults Codex.**

## When to Consult Codex

ALWAYS consult Codex BEFORE:

1. **Design decisions** - How to structure code, which pattern to use
2. **Debugging** - If cause isn't obvious or first fix failed
3. **Implementation strategy** - Multi-step approach design (Codex designs the plan; the `implementer` subagent applies it)
4. **Trade-off evaluation** - Choosing between options

### Trigger Phrases (User Input)

Consult Codex when user says:

| Korean | English |
|----------|---------|
| "어떻게 설계해야 할까?", "어떻게 구현하지?" | "How should I design/implement?" |
| "「왜 안 돌아가지?", "원인은?", "에러가 나요" | "Why doesn't this work?" "Error" |
| "어느 쪽이 좋아?", "비교해 줘", "트레이드오프는?" | "Which is better?" "Compare" |
| "~의 구현 방향을 잡아줘", "~를 어떻게 만들지?" | "Plan implementation of X" "How to build X?" |
| "생각해 줘", "분석해 줘", "깊게 생각해" | "Think" "Analyze" "Think deeper" |

## When NOT to Consult

Skip Codex for simple, straightforward tasks:

- Simple file edits (typo fixes, small changes)
- Following explicit user instructions
- Standard operations (git commit, running tests)
- Tasks with clear, single solutions
- Reading/searching files
- **Code implementation work itself** — that's the `implementer` subagent's job; Codex only consults on the plan, not the apply step.

## Quick Check

Ask yourself: "Am I about to make a non-trivial decision?"

- YES → Consult Codex first
- NO → Proceed with execution

## Failure Handling (Policy update 2026-05-12)

Codex CLI in this environment has been unreliable (recent failures: prompt parse errors from shell-quoting of embedded code, exit code 2 on long inline arguments). When Codex fails — non-zero exit code, empty stdout, parse error, "model not found", auth error, network error — handle it explicitly:

**Subagent MUST NOT** silently fall back to its own independent review.
The subagent's job ends when Codex fails. Producing analysis from the subagent's own model (e.g. Claude Opus) and labeling it as Codex review:
- Bypasses the user's paid Codex subscription
- Hides the breakage so the root cause never gets fixed
- Makes the source of analysis unverifiable (was it Codex insight or just the subagent's own reasoning?)

**Subagent MUST** capture and return:
1. The exact command invoked (with prompt length in bytes).
2. Exit code, stderr snippet (first ~20 lines), stdout snippet if any.
3. A root-cause hypothesis from this list (priorities 1-2 are **verified** real causes observed in this environment on 2026-05-12; 3-6 are unverified contingency causes):
   - **(1, VERIFIED) Trusted-directory check** — error text contains `Not inside a trusted directory and --skip-git-repo-check was not specified`. Fix: add `--skip-git-repo-check` to the command. Required when the cwd is not a git repo.
   - **(2, VERIFIED) Model unsupported for ChatGPT-account auth** — error JSON contains `The 'gpt-5.2-codex' model is not supported when using Codex with a ChatGPT account`. Fix: drop the explicit `--model` flag and let Codex pick the default (`gpt-5.5` as of v0.125.0), which works with ChatGPT-login auth. The verified-good invocation is `codex exec --skip-git-repo-check --sandbox read-only --full-auto "..."`.
   - **(3) Shell quoting** — quotes/backticks/dollar signs/backslashes in the embedded prompt broke the shell parser. Fix: write the prompt to a file and pipe via stdin (`Get-Content prompt.txt | codex exec ...` in PowerShell, `< prompt.txt` in bash).
   - **(4) Argument length** — Windows CMD ~8 KB limit; PowerShell higher but still bounded. Same fix as (3).
   - **(5) Auth / login** — token expired or not logged in.
   - **(6) Network** — no internet, proxy block, OpenAI API outage.
4. A retry suggestion (state which numbered cause your hypothesis points at and the specific fix).

**Main session MUST** report the failure context + hypothesis to the user and ask:
- (a) Retry with a different invocation (e.g. stdin-piped prompt)
- (b) Skip Codex consultation for this task; proceed without external review
- (c) Pause for the user to debug Codex install (auth, version, model availability)

Do not auto-retry or auto-fallback. Wait for user decision.


## How to Consult (via Subagent)

**IMPORTANT: Use subagent to preserve main context.**

### Recommended: Subagent Pattern

Use Task tool with `subagent_type: "general-purpose"`:

```
Task tool parameters:
- subagent_type: "general-purpose"
- run_in_background: true (for parallel work)
- prompt: |
    {Task description}

    Call Codex CLI:
    codex exec --skip-git-repo-check --sandbox read-only --full-auto "
    {Question for Codex}
    " 2>$null

    Return CONCISE summary:
    - Key recommendation
    - Main rationale (2-3 points)
    - Any concerns or risks
```

### Direct Call (Only When Necessary)

Only use direct Bash call when:
- Quick, simple question (< 1 paragraph response expected)
- Subagent overhead not justified

```bash
# Only for simple queries
codex exec --skip-git-repo-check --sandbox read-only --full-auto "Brief question" 2>$null
```

### Sandbox Mode

Codex is consulted in **`read-only`** only. Code changes belong to the `implementer` subagent — Codex provides the design/review/analysis, `implementer` (Sonnet) applies it.

| Mode | Sandbox | Use Case |
|------|---------|----------|
| Analysis | `read-only` | Design review, debugging analysis, trade-offs |

**Language protocol:**
1. Ask Codex in **English**
2. Subagent receives response in **English**
3. Subagent summarizes and returns to main
4. Main reports to user in **Korean**

## Why Subagent Pattern?

- **Context preservation**: Main orchestrator stays lightweight
- **Full analysis**: Subagent can process entire Codex response
- **Concise handoff**: Main only receives actionable summary
- **Parallel work**: Background subagents enable concurrent tasks

**Don't hesitate to delegate. Subagents + Codex = efficient collaboration.**
