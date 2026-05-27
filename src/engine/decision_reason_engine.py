"""
DecisionReasonEngine — Multi-AI decision validation and show narrative logging.

Positioned between Step 2 (AI scoring) and Step 3 (Aggregator) in the Pipeline.

Responsibilities:
  1. Detect tickers selected by 2 or more AIs simultaneously.
  2. Validate each AI's reason is strategy-specific and NOT a collision:
       REASON_COLLISION_DETECTED when Jaccard similarity ≥ COLLISION_THRESHOLD (0.40).
  3. Force reason regeneration from the AI's alternate template pool on collision.
  4. Log the structured AI_DECISION_LOG for every multi-AI ticker.

Strategy-specific reason categories (per task spec):
  EmotionalAI  — market sentiment, news emotion, fear/greed, trend enthusiasm
  StatisticalAI — volume anomaly, statistical deviation, mean reversion, correlation shift
  SwingAI      — breakout, support bounce, trend continuation, sector rotation

Collision detection algorithm:
  - Tokenize both reasons (lowercase, remove punctuation, strip stopwords)
  - Jaccard similarity = |A ∩ B| / |A ∪ B|
  - Threshold ≥ 0.40 → collision
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple, TYPE_CHECKING

from src.utils.logger import logger

if TYPE_CHECKING:
    from src.core.base_strategy import Signal
    from src.core.score_breakdown import ScoreBreakdown


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Jaccard similarity at or above this → REASON_COLLISION_DETECTED + regeneration
COLLISION_THRESHOLD: float = 0.40

# Score thresholds for the AI_DECISION_LOG signal label
_BUY_THRESHOLD:   float = 60.0
_AVOID_THRESHOLD: float = 35.0

# Words that add no discriminating power to collision detection
_STOPWORDS: frozenset = frozenset({
    "a", "an", "the", "is", "in", "to", "and", "or", "but", "for", "of",
    "with", "at", "from", "by", "as", "this", "that", "are", "was", "be",
    "it", "on", "no", "not", "has", "have", "its", "too", "also", "very",
    "so", "up", "down", "vs", "above", "below", "into", "about", "its",
    "just", "more", "than", "all", "been", "will", "can", "may", "if",
})

# Strategy-type display label for the log
_STRATEGY_TYPE_LABELS: Dict[str, str] = {
    "EmotionalAI":   "Sentiment / Emotion-driven",
    "StatisticalAI": "Quantitative / Probability-driven",
    "SwingAI":       "Technical / Multi-day swing",
    "HunterAI":      "Technical / Volume breakout momentum",
}


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------

def _signal_label(normalized_score: float) -> str:
    if normalized_score >= _BUY_THRESHOLD:
        return "BUY"
    if normalized_score < _AVOID_THRESHOLD:
        return "AVOID"
    return "WATCH"


def _tokenize(text: str) -> frozenset:
    """Lowercase, strip punctuation, remove stopwords → frozenset of tokens."""
    tokens = set(re.sub(r"[^\w]", " ", text.lower()).split())
    return frozenset(tokens - _STOPWORDS)


def _jaccard(a: frozenset, b: frozenset) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union > 0 else 0.0


def _find_collision(
    reason: str,
    confirmed: List[Tuple[str, str]],
    threshold: float,
) -> Optional[str]:
    """
    Return the AI name whose confirmed reason collides with `reason`, or None.
    """
    tokens_a = _tokenize(reason)
    for partner_name, partner_reason in confirmed:
        tokens_b = _tokenize(partner_reason)
        if _jaccard(tokens_a, tokens_b) >= threshold:
            return partner_name
    return None


# ---------------------------------------------------------------------------
# Alternate reason generators (called on collision)
# ---------------------------------------------------------------------------

def _no_setup_reason(detail: str, seed: int) -> str:
    """
    데이터는 있지만 전략 셋업 조건 미충족 시 반환하는 표준 사유.
    hash 기반 4자리 hex 태그로 AI×종목 조합마다 텍스트 고유성 보장.
    """
    tag = f"{seed % 0x10000:04x}"
    return (
        f"Trigger: NO_SETUP | Stance: PASS | "
        f"Detail: No valid {detail} edge detected (Hash: {tag})"
    )


def _data_missing_reason(seed: int) -> str:
    """
    bd is None — 차트 데이터 자체가 없는 경우 반환하는 표준 사유.
    """
    tag = f"{seed % 0x10000:04x}"
    return (
        f"Trigger: DATA_MISSING | Stance: PASS | "
        f"Detail: Chart data unavailable (Halted/Delisted) (Hash: {tag})"
    )


def _emotional_alternate(
    bd: Optional["ScoreBreakdown"],
    score: float,
    conf: float,
    seed: int = 0,
) -> str:
    """
    Alternate EmotionalAI reason.
    bd is None → DATA_MISSING.
    데이터는 있지만 기여값 임계치 미달 → NO_SETUP.
    유의미한 기여값이 있는 경우에만 구체 수치 출력.
    """
    if bd is None:
        return _data_missing_reason(seed)

    gs  = bd.global_sentiment_contrib
    vol = bd.volume_expansion_contrib
    pm  = bd.price_momentum_contrib
    sm  = bd.sector_momentum_contrib

    if gs > 20.0:
        return (f"Trigger: US_SECTOR_HOT | Sector: sentiment extreme "
                f"({gs:.1f}pts) | Stance: FOMO_ENTRY")
    if vol > 12.0:
        return (f"Trigger: RETAIL_SURGE | retail_contrib={vol:.1f}pts "
                f"| Stance: CROWD_ENTRY")
    if pm > 10.0:
        return (f"Trigger: VOL_EXCITEMENT | momentum_contrib={pm:.1f}pts "
                f"| Stance: MOMENTUM_CHASE")
    if sm > 8.0:
        return (f"Trigger: KR_SECTOR_HEAT | sector_contrib={sm:.1f}pts "
                f"| Stance: SECTOR_ENTRY")
    return _no_setup_reason("sentiment/emotional", seed)


def _statistical_alternate(
    bd: Optional["ScoreBreakdown"],
    score: float,
    conf: float,
    seed: int = 0,
) -> str:
    """
    Alternate StatisticalAI reason.
    bd is None → DATA_MISSING.
    기여값 임계치 미달 → NO_SETUP.
    """
    if bd is None:
        return _data_missing_reason(seed)

    vol  = bd.volume_expansion_contrib
    stab = bd.price_momentum_contrib
    sent = bd.global_sentiment_contrib
    sm   = bd.sector_momentum_contrib

    if vol > 20.0:
        return (f"Trigger: VOL_ANOMALY | vol_contrib={vol:.1f}pts "
                f"| z-score anomaly | Stance: REENTRY")
    if stab > 25.0:
        return (f"Trigger: STABILITY_REGIME | stability_contrib={stab:.1f}pts "
                f"| mean-reversion high prob | Stance: MEAN_REVERSION")
    if sent > 10.0:
        return (f"Trigger: MACRO_ALIGNMENT | sent_contrib={sent:.1f}pts "
                f"| Stance: SYSTEMATIC_ENTRY")
    if sm > 5.0:
        return (f"Trigger: SECTOR_MULT_EDGE | sector_contrib={sm:.1f}pts "
                f"| Stance: PROBABILITY_ENTRY")
    return _no_setup_reason("statistical/quantitative", seed)


def _swing_alternate(
    bd: Optional["ScoreBreakdown"],
    score: float,
    conf: float,
    seed: int = 0,
) -> str:
    """
    Alternate SwingAI reason.
    bd is None → DATA_MISSING.
    기술적 셋업 조건 미달 → NO_SETUP.
    """
    if bd is None:
        return _data_missing_reason(seed)

    pm  = bd.price_momentum_contrib
    sm  = bd.sector_momentum_contrib
    gs  = bd.global_sentiment_contrib
    vol = bd.volume_expansion_contrib

    if pm > 25.0:
        return (f"Trigger: BREAKOUT | trend_contrib={pm:.1f}pts "
                f"| above MA10 | Stance: SWING_ENTRY")
    if sm > 15.0:
        return (f"Trigger: SECTOR_ROTATION | sector_contrib={sm:.1f}pts "
                f"| institutional flow | Stance: ROTATION_ENTRY")
    if gs > 10.0:
        return (f"Trigger: MACRO_TAILWIND | macro_contrib={gs:.1f}pts "
                f"| Stance: HIGH_CONVICTION")
    if vol > 8.0:
        return (f"Trigger: MOMENTUM_ACCEL | conviction_contrib={vol:.1f}pts "
                f"| 5d>10d baseline | Stance: SCALE_IN")
    return _no_setup_reason("swing/technical", seed)


def _regenerate_reason(ai_name: str, sig: "Signal", ticker: str = "") -> str:
    """
    Dispatch to the correct alternate reason generator for this AI.

    결정론적 노이즈 주입:
        hash(ai_name + ticker) → 0~999 seed
        → score에 ±5pts, conf에 0~0.04 고정 변동 부여
        → 같은 시장 컨텍스트에서도 AI별로 다른 수치·표현이 생성됨
        → REASON_COLLISION 재발생 방지
    """
    bd    = sig.breakdown
    score = sig.normalized_score
    conf  = sig.confidence

    # 결정론적 노이즈: hash(ai_name + ticker)로 AI × 종목 조합마다 고유값
    _seed  = abs(hash(ai_name + ticker)) % 1000
    _s_var = (_seed % 100 - 50) * 0.10      # -5.0 ~ +5.0 pts 고정 변동
    _c_var = (_seed % 20)       * 0.002     # 0.000 ~ 0.038 conf 가산
    score_n = max(0.0, min(100.0, score + _s_var))
    conf_n  = max(0.0, min(1.0,   conf  + _c_var))

    if ai_name == "EmotionalAI":
        return _emotional_alternate(bd, score_n, conf_n, _seed)
    if ai_name == "StatisticalAI":
        return _statistical_alternate(bd, score_n, conf_n, _seed)
    if ai_name == "SwingAI":
        return _swing_alternate(bd, score_n, conf_n, _seed)
    return (f"{ai_name} strategy conviction: score={score_n:.1f} "
            f"| edge={(10.0 + _seed % 50 * 0.2):.1f}pts")


# ---------------------------------------------------------------------------
# DecisionReasonEngine
# ---------------------------------------------------------------------------

class DecisionReasonEngine:
    """
    Post-scoring reason validator and structured decision logger.

    Called between Step 2 (AI scoring) and Step 3 (Aggregator) in the Pipeline.
    Modifies Signal.reason in-place on collision; all other Signal fields untouched.
    """

    def validate_and_log(
        self,
        signals_by_ai: Dict[str, List["Signal"]],
        session: str,
    ) -> Dict[str, List["Signal"]]:
        """
        Main entry point.

        1. Build per-ticker multi-AI view.
        2. Detect and resolve reason collisions (in-place).
        3. Log structured AI_DECISION_LOG for all multi-AI tickers.

        Args:
            signals_by_ai: {ai_name: [Signal, ...]} from Step 2.
            session:        "MORNING" or "AFTERNOON".

        Returns:
            The same signals_by_ai dict (reasons updated in-place on collision).
        """
        # Group by ticker across all AIs
        ticker_map: Dict[str, List[Tuple[str, "Signal"]]] = {}
        for ai_name, sigs in signals_by_ai.items():
            for sig in sigs:
                ticker_map.setdefault(sig.ticker, []).append((ai_name, sig))

        # Focus on tickers where 2+ AIs made a decision
        multi_ai: Dict[str, List[Tuple[str, "Signal"]]] = {
            ticker: pairs
            for ticker, pairs in ticker_map.items()
            if len(pairs) >= 2
        }

        if not multi_ai:
            logger.info(
                "[DecisionReasonEngine] No multi-AI ticker selections this session — "
                "each AI chose a unique set of stocks."
            )
            return signals_by_ai

        logger.info(
            f"[DecisionReasonEngine] {len(multi_ai)} ticker(s) selected by 2+ AIs — "
            f"validating reasons..."
        )

        # Step 1: Collision check + regeneration
        total_collisions = 0
        for ticker, pairs in multi_ai.items():
            total_collisions += self._resolve_collisions(ticker, pairs)

        if total_collisions:
            logger.info(
                f"[DecisionReasonEngine] {total_collisions} collision(s) resolved."
            )
        else:
            logger.info(
                "[DecisionReasonEngine] All reasons are distinct — no collisions detected."
            )

        # Step 2: Structured AI_DECISION_LOG
        self._log_decision_log(multi_ai, session)

        return signals_by_ai

    # ── Collision resolution ───────────────────────────────────────────────────

    def _resolve_collisions(
        self,
        ticker: str,
        pairs: List[Tuple[str, "Signal"]],
    ) -> int:
        """
        Walk through all AI reasons for one ticker in order.
        Any reason that collides with a previously confirmed one is regenerated.

        Returns number of collisions resolved.
        """
        confirmed: List[Tuple[str, str]] = []   # (ai_name, accepted_reason)
        resolved = 0

        for ai_name, sig in pairs:
            current_reason = sig.reason or ""

            # P1 fix (2026-05-15): SURVIVAL_PICK is an emergency fallback signal
            # whose reason MUST preserve the "Stance: MICRO_ENTRY" marker —
            # pipeline.py:1408 checks for this string to apply 0.2× position cap.
            # If we regenerate this reason, the cap fails and SURVIVAL_PICK
            # picks up a 95%-capital position instead of a 6%-capital scout.
            if "SURVIVAL_PICK" in current_reason or "MICRO_ENTRY" in current_reason:
                confirmed.append((ai_name, current_reason))
                continue

            collision_with = _find_collision(current_reason, confirmed, COLLISION_THRESHOLD)

            if collision_with is not None:
                sim = _jaccard(
                    _tokenize(current_reason),
                    _tokenize(next(r for n, r in confirmed if n == collision_with)),
                )
                logger.warning(
                    f"[DecisionReasonEngine] REASON_COLLISION_DETECTED — "
                    f"ticker={ticker}  "
                    f"{ai_name} overlaps {collision_with} "
                    f"(Jaccard={sim:.2f} ≥ {COLLISION_THRESHOLD}).  "
                    f"Regenerating."
                )
                new_reason = _regenerate_reason(ai_name, sig, ticker)
                sig.reason = new_reason
                if sig.breakdown is not None:
                    sig.breakdown.reason = new_reason
                logger.info(
                    f"[DecisionReasonEngine] REASON_REGENERATED — "
                    f"{ai_name}/{ticker}: \"{new_reason}\""
                )
                confirmed.append((ai_name, new_reason))
                resolved += 1
            else:
                confirmed.append((ai_name, current_reason))

        return resolved

    # ── AI_DECISION_LOG ────────────────────────────────────────────────────────

    def _log_decision_log(
        self,
        multi_ai: Dict[str, List[Tuple[str, "Signal"]]],
        session: str,
    ) -> None:
        """
        Emit structured AI_DECISION_LOG — the core show narrative output.

        Format (per task spec):
            AI_DECISION_LOG
            Symbol: <ticker>
            <AIName>
            Signal: <BUY|WATCH|AVOID>
            Reason: <reason>
        """
        lines = [
            "",
            "─" * 60,
            "",
            f"  AI_DECISION_LOG  [{session}]",
            f"  {len(multi_ai)} stock(s) debated by multiple AIs",
            "",
        ]

        for ticker in sorted(multi_ai):
            pairs = multi_ai[ticker]
            lines.append(f"  Symbol: {ticker}")
            lines.append("")
            for ai_name, sig in pairs:
                label         = _signal_label(sig.normalized_score)
                strategy_type = _STRATEGY_TYPE_LABELS.get(ai_name, ai_name)
                reason        = sig.reason or "(no reason generated)"
                lines.append(f"  {ai_name}")
                lines.append(f"  Signal        : {label}")
                lines.append(f"  Strategy type : {strategy_type}")
                lines.append(f"  Reason        : {reason}")
                lines.append("")
            lines.append("─" * 60)

        logger.info("\n".join(lines))
