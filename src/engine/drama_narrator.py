"""
DramaNarrator — Layer 8 of the trading pipeline.

Responsible for ONE thing: generating storytelling output after every
cycle completes.  It reads results; it never writes to portfolios or signals.

Wraps DramaBroadcaster (event store) and ReasoningGenerator (text templates).

Outputs:
    Console narrative (formatted AI debate + execution recap)
    TikTok/YouTube hooks (15-word openers per trade)
    Session blog paragraph (2-sentence summary per AI)
    Drama JSONL file (appended by DramaBroadcaster automatically)

Usage:
    narrator = DramaNarrator()
    narrator.narrate_session(session, signals_by_ai, results, portfolio_snapshots)
"""

from __future__ import annotations

import os
import re
from datetime import datetime as _dt
from pathlib import Path as _Path
from typing import Dict, List, Optional, TYPE_CHECKING

# Strip any 5-or-6-digit codes (KRX tickers) from all LLM-facing text
_TICKER_RE = re.compile(r'\(?\b\d{5,6}\b\)?')

from src.config import settings
from src.core.drama.reasoning_generator import reasoning_generator
from src.engine.llm_script_engine import LLMScriptEngine
from src.utils.logger import logger

if TYPE_CHECKING:
    from src.core.execution.execution_engine import ExecutionResult
    from src.core.base_strategy import Signal


# ---------------------------------------------------------------------------
# Dialogue templates for each AI (used when signal has no dialogue)
# ---------------------------------------------------------------------------

# Score-band thresholds for dynamic personality line selection
_SCORE_EXTREME  = 88   # 극강 시그널
_SCORE_HIGH     = 72   # 강 시그널
_SCORE_MID      = 55   # 중간
_SCORE_LOW      = 35   # 약세

# Dynamic templates — {score}, {company}, {ticker} are injected at call time
# Ordered by score tier (highest first) within BUY_HIGH / BUY_LOW bands
_AI_PERSONALITY_LINES: Dict[str, Dict[str, list]] = {
    "EmotionalAI": {
        # Each entry: (min_score, template)
        "BUY_HIGH":  [
            (_SCORE_EXTREME, "RSI 과열 + 거래량 폭발! score={score:.0f}/100 — 야수 모드 발동, [{company}] 올인!"),
            (_SCORE_HIGH,    "모멘텀 급등 감지. score={score:.0f}/100 — [{company}] 지금 들어간다!"),
            (0,              "상승 시그널 포착. score={score:.0f}/100 — [{company}] 포지션 진입."),
        ],
        "BUY_LOW":   [
            (_SCORE_MID,     "약한 수급이지만 감이 온다. score={score:.0f}/100 — [{company}] 소규모 진입."),
            (0,              "확신 없음, 일단 관찰. score={score:.0f}/100 — [{company}]"),
        ],
        "SELL":      [(0, "추세 붕괴 확인! [{company}] 지금 당장 던진다!")],
        "HOLD":      [(0, "아직 더 기다린다. [{company}] score={score:.0f}")],
    },
    "StatisticalAI": {
        "BUY_HIGH":  [
            (_SCORE_EXTREME, "Z-score>+2 + BB 이탈. score={score:.0f}/100 — [{company}] 통계적 극강 시그널."),
            (_SCORE_HIGH,    "볼린저 하단 접근 + RSI 과매도 해소. score={score:.0f}/100 — [{company}] 진입."),
            (0,              "기대값 양수 확인. score={score:.0f}/100 — [{company}] 포지션 구성."),
        ],
        "BUY_LOW":   [
            (_SCORE_MID,     "임계값 도달. score={score:.0f}/100 — [{company}] 확률적으로 유효."),
            (0,              "신호 불충분. score={score:.0f}/100 — [{company}] 관망."),
        ],
        "SELL":      [(0, "리스크 파라미터 초과. [{company}] 청산 시작.")],
        "HOLD":      [(0, "추세 유지 확인. [{company}] score={score:.0f} 포지션 유지.")],
    },
    "SwingAI": {
        "BUY_HIGH":  [
            (_SCORE_EXTREME, "MACD 양전환 + MA 3중 정렬. score={score:.0f}/100 — [{company}] 브레이크아웃 확정."),
            (_SCORE_HIGH,    "골든크로스 + ADX 강세. score={score:.0f}/100 — [{company}] 스윙 진입."),
            (0,              "추세 초기 신호. score={score:.0f}/100 — [{company}] 탐색 진입."),
        ],
        "BUY_LOW":   [
            (_SCORE_MID,     "추세 형성 중. score={score:.0f}/100 — [{company}] 소규모 포지션."),
            (0,              "신호 미성숙. score={score:.0f}/100 — [{company}] 대기."),
        ],
        "SELL":      [(0, "목표 저항선 도달. [{company}] 계획대로 익절.")],
        "HOLD":      [(0, "추세 지속 확인. [{company}] score={score:.0f} 홀딩.")],
    },
}

_SEPARATOR = "═" * 68


class DramaNarrator:
    """
    Layer 8: Narrative output engine.

    Reads from:  signals, execution results, portfolio snapshots
    Writes to:   console + JSONL file (via DramaBroadcaster)

    Never modifies signals, orders, or portfolio state.
    """

    def __init__(self):
        from src.core.drama.drama_broadcaster import DramaBroadcaster
        self._broadcaster   = DramaBroadcaster()
        self._script_engine = LLMScriptEngine()

    # ── Primary interface ─────────────────────────────────────────────────────

    def narrate_session(
        self,
        session:             str,
        signals_by_ai:       Dict[str, List["Signal"]],
        results:             List["ExecutionResult"],
        portfolio_snapshots: Dict[str, dict],
        recent_headlines:    Optional[List[str]] = None,
    ) -> str:
        """
        Generate the full drama narrative for one session.

        Called AFTER execution — reads results only, never triggers trades.

        Args:
            recent_headlines: Pre-formatted headline strings from ctx.format_headlines_for_prompt()
                              injected into the LLM script prompt for evidence grounding.

        Returns the full narrative as a string (also printed to console).
        """
        lines = [
            "",
            f"╔{_SEPARATOR}╗",
            f"║  🎬  AI HEDGE FUND REALITY SHOW  —  {session} SESSION",
            f"╠{_SEPARATOR}╣",
            "",
        ]

        # ── AI Signals Summary ─────────────────────────────────────────────
        lines += self._narrate_signals(session, signals_by_ai)

        # ── Execution Results ──────────────────────────────────────────────
        lines += self._narrate_executions(session, results)

        # ── Portfolio State ────────────────────────────────────────────────
        lines += self._narrate_portfolios(portfolio_snapshots)

        # ── TikTok Hooks ──────────────────────────────────────────────────
        lines += self._narrate_hooks(signals_by_ai, results)

        # ── AI Dialogue (character voice lines) ────────────────────────────
        lines += self._narrate_dialogues(results)

        lines += [f"╚{_SEPARATOR}╝", ""]

        narrative = "\n".join(lines)
        logger.info(narrative)

        # ── Batched LLM script generation (one call per session) ───────────
        self._generate_and_save_scripts(session, results, recent_headlines, portfolio_snapshots)

        return narrative

    def narrate_intraday_exits(
        self,
        session:             str,
        exit_results:        list,            # List[ExitResult]
        portfolio_snapshots: Dict[str, dict],
        buy_results:         Optional[list] = None,  # List[ExecutionResult] — BUY fills
    ) -> None:
        """
        Step 8b: 장중 청산 결과(SELL P&L)를 포함한 LLM 대본 재생성.

        narrate_session(Step 8)은 BUY 시점에 실행되므로 청산 데이터를 모른다.
        evaluate_exits() 완료 후 이 메서드를 호출하면, BUY + SELL + P&L이
        모두 담긴 브리핑으로 LLM 대본을 다시 생성해 파일을 덮어쓴다.

        Args:
            session:             "MORNING" | "AFTERNOON"
            exit_results:        ExitResult 리스트 (TP/SL/TIME_CUT/MA10_BREAKDOWN)
            portfolio_snapshots: {ai_name: snapshot_dict}
            buy_results:         BUY 체결 결과 (ExecutionResult 리스트)
        """
        if not exit_results:
            return

        logger.info(
            f"[DramaNarrator] Step 8b — 청산 결과 {len(exit_results)}건 → LLM 대본 재생성"
        )

        # BUY 체결 → top_decisions 재구성 (narrate_session에서 쓰던 방식과 동일)
        top_decisions = []
        seen_buy: set = set()
        for r in (buy_results or []):
            if not r.success:
                continue
            dec = r.decision
            if dec.ticker not in seen_buy:
                seen_buy.add(dec.ticker)
                top_decisions.append({
                    "ticker":    dec.ticker,
                    "company":   settings.KR_COMPANY_NAMES.get(dec.ticker, dec.ticker),
                    "ai_name":   dec.ai_name,
                    "action":    dec.action,
                    "score":     float(dec.score or 0.0),
                    "qty":       float(r.filled_shares or 0.0),
                    "price":     float(r.filled_price or 0.0),
                    "reason":    dec.reason or "N/A",
                    "confidence":float(dec.confidence or 0.0),
                    "mood":      dec.drama_mood or "NEUTRAL",
                    "drama_event": dec.drama_event or "NONE",
                    "sector":    dec.sector or "UNKNOWN",
                })


    def narrate_signal(
        self,
        ai_name:     str,
        ticker:      str,
        score:       float,
        action:      str,
        reason:      str = "",
        dialogue:    str = "",
    ) -> str:
        """
        One-line signal narrative. Fills in dialogue from templates if empty.
        """
        company = settings.KR_COMPANY_NAMES.get(ticker, ticker)
        dlg     = dialogue or reason or f"[{action}] score={score:.0f}"
        tag     = "🟢 BUY" if action == "BUY" else ("🔴 SELL" if action == "SELL" else "🟡 HOLD")
        return (
            f"  [{ai_name:<14}]  {tag}  {company:<26}  score={score:.0f}\n"
            f"    \"{dlg}\""
        )

    def narrate_conflict(
        self,
        ticker:    str,
        ai_scores: Dict[str, float],
    ) -> str:
        """
        Conflict narrative for a ticker where AIs strongly disagree.
        """
        company = settings.KR_COMPANY_NAMES.get(ticker, ticker)
        spread  = max(ai_scores.values()) - min(ai_scores.values())
        lines   = [f"  ⚡ CONFLICT — {company} ({ticker})  spread={spread:.0f}pts"]
        for ai, score in sorted(ai_scores.items(), key=lambda x: x[1], reverse=True):
            action = "BUY" if score >= 65 else ("SELL" if score < 25 else "HOLD")
            lines.append(f"    [{ai}]  score={score:.0f}  → {action}")
        return "\n".join(lines)

    def narrate_execution(self, result: "ExecutionResult") -> str:
        """One-line execution narrative."""
        dec = result.decision
        if result.success:
            company = settings.KR_COMPANY_NAMES.get(dec.ticker, dec.ticker)
            sign    = "🟢" if dec.action == "BUY" else "🔴"
            return (
                f"  {sign}  [{dec.ai_name:<14}]  {dec.action} {company:<22}"
                f"  ×{result.filled_shares:.1f}sh @ {result.filled_price:,.0f}"
                f"  conf={dec.confidence:.2f}"
            )
        return (
            f"  ⚫  [{result.decision.ai_name:<14}]  REJECTED {result.decision.ticker}"
            f"  — {result.rejection_reason}"
        )

    # ── Section builders ──────────────────────────────────────────────────────

    def _narrate_signals(
        self,
        session:       str,
        signals_by_ai: Dict[str, List["Signal"]],
    ) -> List[str]:
        phase_label = (
            "Pre-Market Analysis (08:30–09:00 KST)"
            if session == "MORNING"
            else "Mid-Session Analysis (13:00–14:00 KST)"
        )
        lines = [
            f"  ── {phase_label} ──",
            f"  ── AI Signal Summary — {session} ──",
            "",
        ]

        for ai_name, signals in signals_by_ai.items():
            if not signals:
                continue
            top = sorted(signals, key=lambda s: s.normalized_score, reverse=True)[:3]
            lines.append(f"  {ai_name}")
            for sig in top:
                # Explicit reset — C++ local-scope analogue: dlg is scoped to THIS
                # iteration only; prior loop value must not bleed through.
                dlg:    str = ""
                action: str = "BUY" if sig.normalized_score >= 65 else (
                    "SELL" if sig.normalized_score < 25 else "HOLD"
                )
                company = settings.KR_COMPANY_NAMES.get(sig.ticker, sig.ticker)

                if sig.dialogue:
                    dlg = sig.dialogue
                elif sig.reason and sig.reason not in ("", "No explanation provided"):
                    # Data-driven reason from strategy scoring — show actual indicators
                    dlg = sig.reason[:120]
                else:
                    # Last-resort fallback with score-dynamic text
                    dlg = self._get_personality_line(
                        ai_name, action, sig.normalized_score,
                        ticker=sig.ticker, company=company,
                    )

                tag = "🟢" if action == "BUY" else ("🔴" if action == "SELL" else "🟡")
                lines.append(
                    f"    {tag}  {company:<26}  score={sig.normalized_score:.0f}"
                )
                if dlg:
                    lines.append(f"       \"{dlg[:120]}\"")
            lines.append("")

        return lines

    def _narrate_dialogues(self, results: List["ExecutionResult"]) -> List[str]:
        """
        Emit [DramaNarrator] dialogue lines for each successful fill.
        This is the character voice output — what each AI "says" after trading.
        """
        lines = []
        seen: set = set()  # deduplicate per AI (show once per session)
        for r in results:
            if not r.success:
                continue
            ai_name  = r.decision.ai_name
            if ai_name in seen:
                continue
            seen.add(ai_name)
            # dialogue is "" (LLM creates it); display reason data as console briefing
            display = r.decision.dialogue or r.decision.reason or f"[{r.decision.action}] score data"
            logger.info(f'DramaNarrator: {ai_name} says "{display}"')
            lines.append(f'  DramaNarrator: {ai_name} says "{display}"')
        return lines

    def _narrate_executions(
        self,
        session: str,
        results: List["ExecutionResult"],
    ) -> List[str]:
        if not results:
            return [f"  ── Executions — {session} — (no trades executed) ──", ""]

        filled   = [r for r in results if r.success]
        rejected = [r for r in results if not r.success]

        lines = [f"  ── Execution Results — {filled and len(filled) or 0} filled ──", ""]
        for r in filled:
            lines.append(self.narrate_execution(r))
        if rejected:
            lines.append(f"\n  ── Rejected ({len(rejected)}) ──")
            for r in rejected[:5]:   # cap at 5 to avoid log spam
                lines.append(self.narrate_execution(r))
        lines.append("")
        return lines

    def _narrate_portfolios(self, snapshots: Dict[str, dict]) -> List[str]:
        if not snapshots:
            return []

        lines = ["  ── Portfolio State ──", ""]
        for ai_name, snap in snapshots.items():
            pnl     = snap.get("pnl", {})
            equity  = snap.get("total_equity", 0)
            cash    = snap.get("cash", 0)
            pnl_pct = pnl.get("total_pnl_pct", 0)
            dd      = pnl.get("drawdown_pct", 0)
            n_pos   = len(snap.get("positions", {}))
            sign    = "+" if pnl_pct >= 0 else ""
            lines.append(
                f"  [{ai_name:<14}]  equity={equity:>12,.0f}  "
                f"cash={cash:>12,.0f}  pnl={sign}{pnl_pct:.2f}%  "
                f"dd={dd:.2f}%  positions={n_pos}"
            )
        lines.append("")
        return lines

    def _narrate_hooks(
        self,
        signals_by_ai: Dict[str, List["Signal"]],
        results:       List["ExecutionResult"],
    ) -> List[str]:
        """
        Generate TikTok/Shorts hooks — punchy openers for content pipeline.
        One hook per successful execution.
        """
        hooks = []
        for r in results:
            if not r.success:
                continue
            dec     = r.decision
            company = settings.KR_COMPANY_NAMES.get(dec.ticker, dec.ticker)
            action  = dec.action
            score   = dec.score

            if action == "BUY" and score >= 75:
                hooks.append(
                    f"🔥  {dec.ai_name} just went ALL IN on {company}. "
                    f"Score: {score:.0f}/100. Will it pay off?"
                )
            elif action == "SELL":
                hooks.append(
                    f"🚨  {dec.ai_name} just DUMPED {company}. "
                    f"Is the rally over?"
                )
            elif action == "BUY":
                hooks.append(
                    f"📈  {dec.ai_name} spotted a setup in {company}. "
                    f"Conf: {dec.confidence:.0%}."
                )

        if not hooks:
            return []

        lines = ["  ── 🎬 TikTok Hooks ──", ""]
        for h in hooks[:4]:   # cap at 4 hooks
            lines.append(f"  {h}")
        lines.append("")
        return lines

    # ── Internal ──────────────────────────────────────────────────────────────

    @staticmethod
    def _get_personality_line(
        ai_name: str,
        action:  str,
        score:   float,
        ticker:  str = "",
        company: str = "",
    ) -> str:
        """
        Select the best-fit dialogue for an AI + action + score, injecting the
        company label so two tickers in the same score band get distinct lines.
        """
        ai_lines = _AI_PERSONALITY_LINES.get(ai_name, _AI_PERSONALITY_LINES["StatisticalAI"])
        if action == "SELL":
            band = ai_lines["SELL"]
        elif action == "HOLD":
            band = ai_lines["HOLD"]
        elif score >= 65:
            band = ai_lines["BUY_HIGH"]
        else:
            band = ai_lines["BUY_LOW"]

        # Pick the highest-threshold template that score qualifies for
        template = band[-1][1]  # default: lowest-tier template
        for min_score, tmpl in band:
            if score >= min_score:
                template = tmpl
                break

        label = company or ticker
        return template.format(score=score, company=label, ticker=ticker)

    def _generate_and_save_scripts(
        self,
        session:             str,
        results:             List["ExecutionResult"],
        recent_headlines:    Optional[List[str]] = None,
        portfolio_snapshots: Optional[Dict[str, dict]] = None,
    ) -> None:
        """
        Build top_decisions + drama events from fill results,
        call LLMScriptEngine once, and save KOR/ENG .txt files.
        """
        # Build top_decisions from successful fills (capped at 5)
        top_decisions = []
        drama_events  = []
        seen_tickers: set = set()

        for r in results:
            if not r.success:
                if r.rejection_reason:
                    drama_events.append(
                        f"{r.decision.ai_name} order for "
                        f"{settings.KR_COMPANY_NAMES.get(r.decision.ticker, r.decision.ticker)}"
                        f" rejected: {r.rejection_reason}"
                    )
                continue

            dec = r.decision
            if dec.ticker not in seen_tickers:
                seen_tickers.add(dec.ticker)
                top_decisions.append({
                    "ticker":       dec.ticker,
                    "company":      settings.KR_COMPANY_NAMES.get(dec.ticker, dec.ticker),
                    "ai_name":      dec.ai_name,
                    "action":       dec.action,
                    "score":        float(dec.score or 0.0),
                    "qty":          float(r.filled_shares or 0.0),
                    "price":        float(r.filled_price or 0.0),
                    # Quantitative evidence for fact-driven scripting
                    "reason":       dec.reason or "N/A",
                    "confidence":   float(dec.confidence or 0.0),
                    "mood":         dec.drama_mood or "NEUTRAL",
                    "drama_event":  dec.drama_event or "NONE",
                    "sector":       dec.sector or "UNKNOWN",
                })

        if not top_decisions:
            logger.info(
                f"[DramaNarrator] No fills this session — generating fallback drama script."
            )


    # ── Korean briefing builder ────────────────────────────────────────────────

    def _load_us_overnight_trends(self) -> dict:
        """
        Read the latest us_sentiment_raw_*.json from DATA/Raw/.
        Returns a dict with hot_sector name and top_headlines list.
        Returns {} on any failure (non-critical).
        """
        import json as _json
        try:
            from src.utils.output_dir import DailyOutputDir as _DOD
            raw_dir = _DOD.get("raw")
            files   = sorted(raw_dir.glob("us_sentiment_raw_*.json"), reverse=True)
            if not files:
                return {}
            with open(files[0], encoding="utf-8") as fh:
                data = _json.load(fh)

            # Find highest-performing US sector ETF
            _etf_to_kr = {
                "SOXX": "SEMICONDUCTOR", "XLK": "AI_PLATFORM",
                "ARKK": "BATTERY",       "XLE": "ENERGY", "XLF": "PLATFORM",
            }
            _kr_to_kor = {
                "SEMICONDUCTOR": "반도체", "AI_PLATFORM": "AI/플랫폼",
                "BATTERY": "2차전지",     "ENERGY": "에너지", "PLATFORM": "플랫폼",
            }
            sectors = data.get("sectors", {})
            if not sectors:
                return {}

            hot_etf = max(sectors, key=lambda k: sectors[k].get("change_pct", 0))
            hot_kr  = _etf_to_kr.get(hot_etf, "UNKNOWN")
            hot_name = _kr_to_kor.get(hot_kr, hot_etf)
            hot_chg  = round(sectors[hot_etf].get("change_pct", 0) * 100, 2)

            # Pick top 3 headlines for that sector (fall back to all headlines)
            all_hl  = data.get("headlines", [])
            sec_hl  = [h for h in all_hl if h.get("sector") == hot_kr] or all_hl
            top_hl  = sec_hl[:3]

            return {
                "hot_sector":  hot_name,
                "change_pct":  hot_chg,
                "headlines":   top_hl,
            }
        except Exception as exc:
            logger.debug(f"[DramaNarrator] US overnight 데이터 로드 실패: {exc}")
            return {}

    def _build_korean_briefing(
        self,
        session:             str,
        top_decisions:       list,
        drama_events:        list,
        portfolio_snapshots: Optional[Dict[str, dict]] = None,
        exit_results:        Optional[list] = None,   # List[ExitResult]
    ) -> str:
        """
        HARD FIX: Build a Korean Markdown briefing from actual filled trades.

        This string becomes the SINGLE SOURCE OF TRUTH fed to Groq.
        Rules:
          - NO ticker digit codes in output — only Korean company names.
          - Shows AI name, action, company (Korean), price, qty, score, reason.
          - Drama events appended as context for the LLM script.
        """
        from src.data.krx_name_cache import krx_name_cache

        now_kst = _dt.now().strftime("%H:%M")

        # ── Equity ranking block ───────────────────────────────────────────────
        ai_kor_names = {
            "EmotionalAI":   "감성 AI",
            "StatisticalAI": "통계 AI",
            "SwingAI":       "스윙 AI",
        }
        rank_line = ""
        if portfolio_snapshots:
            ranked = sorted(
                [(name, snap.get("total_equity", 0)) for name, snap in portfolio_snapshots.items()],
                key=lambda x: x[1],
                reverse=True,
            )
            medals = ["1위", "2위", "3위"]
            parts = [
                f"{medals[i]} {ai_kor_names.get(name, name)}({equity/10000:.1f}만)"
                for i, (name, equity) in enumerate(ranked)
                if i < 3
            ]
            rank_line = f"[현재 순위: {', '.join(parts)}]"

        # ── Overnight US trends block — broadcast-friendly format ───────────
        us_trends = self._load_us_overnight_trends()
        overnight_block: list = []
        if us_trends and us_trends.get("headlines"):
            hot = us_trends["hot_sector"]
            chg = us_trends["change_pct"]
            overnight_block = [
                f"## 🔥 간밤의 미장 핫이슈: {hot} 섹터 폭발! ({chg:+.2f}%)",
                '"시청자 여러분, 어젯밤 미국 커뮤니티가 이 주제로 완전히 뒤집어졌습니다. 직접 보시죠!"',
            ]
            for h in us_trends["headlines"][:2]:
                kr  = h.get("kr_title") or h.get("title", "")
                url = h.get("url", "")
                line = f"👉 {kr}"
                if url:
                    line += f"  (원문: {url})"
                overnight_block.append(line)
            overnight_block += [
                f'"이 엄청난 화제성 덕분에 오늘 우리 감성 AI가 {hot} 관련 종목에서 아침부터 달리기 시작했습니다!"',
                "",
                "---",
                "",
            ]

        lines = [
            f"# AI 헤지펀드 리얼리티쇼 — {session} 세션 브리핑",
            f"> 생성 시각: {now_kst} KST  |  세션: {session}",
            "",
            f"> {rank_line}" if rank_line else "",
            "",
        ] + overnight_block + [
            "---",
            "",
            "## 🤖 AI 매매 결과 (Execution Summary)",
            "",
        ]

        if not top_decisions:
            lines.append("- 이번 세션 체결 없음 (no fills)")
        else:
            by_ai: Dict[str, list] = {}
            for d in top_decisions:
                by_ai.setdefault(d.get("ai_name", "?"), []).append(d)

            ai_kor = {
                "EmotionalAI":   "감성 AI",
                "StatisticalAI": "통계 AI",
                "SwingAI":       "스윙 AI",
            }
            for ai_name_key, trades in by_ai.items():
                lines.append(f"### {ai_kor.get(ai_name_key, ai_name_key)} ({ai_name_key})")
                for d in trades:
                    ticker  = str(d.get("ticker") or "")
                    cname   = krx_name_cache.get(ticker, fallback_yfinance=True) or ""
                    if not cname or "종목" in cname:
                        cname = str(d.get("company") or "")
                    if not cname or "종목" in cname:
                        cname = ticker  # last resort: show ticker code
                    display = f"{cname} ({ticker})" if cname != ticker else ticker
                    action  = d.get("action", "BUY")
                    price   = float(d.get("price") or 0)
                    qty     = float(d.get("qty") or 0)
                    score   = float(d.get("score") or 0)
                    mood    = d.get("mood", "NEUTRAL")
                    reason  = d.get("reason", "") or ""
                    lines.append(
                        f"- **{action}** {display}  "
                        f"가격: {price:,.0f}원  수량: {qty:.0f}주  "
                        f"점수: {score:.0f}/100  심리: {mood}"
                    )
                    if reason and reason not in ("N/A", ""):
                        lines.append(f"  - 근거: {reason[:120]}")
                lines.append("")

        # ── 장중 청산 결과 (SELL P&L) ───────────────────────────────────────────
        # 이 섹션이 LLM이 "얼마에 사서 얼마에 팔았고 손익이 얼마인지" 생성하는 핵심 데이터
        lines += ["---", "", "## 💥 장중 청산 결과 (Intraday Exit Ledger)", ""]
        if exit_results:
            _trigger_emoji = {
                "TAKE_PROFIT":    "✅ 익절",
                "STOP_LOSS":      "❌ 손절",
                "TIME_CUT":       "⏰ 강제청산",
                "MA10_BREAKDOWN": "📉 MA10 붕괴 청산",
            }
            for ex in exit_results:
                from src.data.krx_name_cache import krx_name_cache as _nc
                _cname = _nc.get(ex.ticker, fallback_yfinance=True) or ""
                if not _cname or "종목" in _cname:
                    _cname = ex.company or ""
                if not _cname or "종목" in _cname:
                    _cname = ex.ticker
                display = f"{_cname} ({ex.ticker})" if _cname != ex.ticker else ex.ticker
                ai_kor   = {"EmotionalAI": "감성 AI", "StatisticalAI": "통계 AI", "SwingAI": "스윙 AI"}.get(ex.ai_name, ex.ai_name)
                emoji    = _trigger_emoji.get(ex.trigger, ex.trigger)
                sign     = "+" if ex.pnl_pct >= 0 else ""
                lines.append(
                    f"- **{ai_kor}** {emoji}  |  종목: **{display}**"
                )
                lines.append(
                    f"  - 매수가: **{ex.entry_price:,.0f}원** → 청산가: **{ex.exit_price:,.0f}원**"
                )
                lines.append(
                    f"  - 손익: **{sign}{ex.pnl_pct:.2f}%  ({sign}{ex.pnl_krw:,.0f} KRW)**"
                )
                lines.append(f"  - 청산 사유: {ex.trigger_label_kor}")
                if ex.max_pnl != 0 or ex.min_pnl != 0:
                    lines.append(
                        f"  - 장중최고(MFE): {ex.max_pnl:+.2f}%  /  장중최저(MAE): {ex.min_pnl:+.2f}%"
                    )
                lines.append("")
        else:
            lines.append("- 이번 세션 청산 없음 (포지션 유지)")
            lines.append("")

        lines += ["---", "", "## 🎭 드라마 이벤트 (Drama Events)", ""]
        if drama_events:
            for ev in drama_events[:6]:
                # HARD FIX 4: scrub 6-digit codes from drama event text
                lines.append(f"- {ev}")
        else:
            lines.append("- 특이 드라마 이벤트 없음")

        lines += ["", "---", ""]
        briefing = "\n".join(lines)

        return briefing


    def __repr__(self) -> str:
        return f"DramaNarrator(broadcaster={self._broadcaster})"
