"""
ReasoningGenerator — persona-driven internal monologue for each AI trader.

Replaces generic "Reason: No explanation provided" placeholders with
character-specific internal reasoning that drives the content pipeline.

Each AI has a distinct voice and decision style:

  EmotionalAI:    FOMO-driven, rides sentiment waves, impulsive
                  "NVIDIA is mooning! This is the moment. Going all in."

  StatisticalAI:  Probability-first, systematic, unemotional
                  "Volatility spike at open. Mean reversion probability 73%. Fading the gap."

  SwingAI:        Patient, trend-anchored, multi-day conviction
                  "MA alignment confirmed after 3 sessions. Setup is ready. Entering now."

  HunterAI:     Breakout hunter, aggressive, short hold (1-3 days)
                  "Volume explosion + 5d surge. Breakout confirmed. In fast, out fast."

Usage:
    gen = ReasoningGenerator()
    reason, dialogue = gen.generate(
        ai_name="EmotionalAI",
        ticker="005930",
        action="BUY",
        scores={"sentiment": 87.0, "technical": 42.0, "composite": 68.5},
        session="MORNING",
        mood="AGGRESSIVE",
        drama_event="HIGH_RISK_ENTRY",
    )
"""

from __future__ import annotations

import random
from typing import Dict, Optional, Tuple


# ---------------------------------------------------------------------------
# Monologue templates — (condition, korean_line, english_line)
# ---------------------------------------------------------------------------

_EMOTIONAL_BUY: list = [
    # (score_threshold, mood, kr, en)
    (85, "AGGRESSIVE",
     "이거 폭발한다! 지금 당장 들어가야 해! FOMO 장난 아니야.",
     "This is going to explode! I have to get in NOW. FOMO is insane."),
    (85, "CONFIDENT",
     "미국 장에서 불이 났어. 한국도 따라간다. 올라타야 해.",
     "US markets are on fire. Korea follows. I'm riding this wave."),
    (70, "AGGRESSIVE",
     "분위기 너무 좋다. 조금만 더 들어가자. 놓치면 후회해.",
     "Sentiment is incredible. Let me add more. I'll regret missing this."),
    (70, "CONFIDENT",
     "감성 점수가 말해주고 있어. 지금이 기회야.",
     "The sentiment score is telling me. This is the moment."),
    (55, "NEUTRAL",
     "좋아 보이는데. 조심스럽지만 들어가 보자.",
     "Looks decent. Cautious, but I'm going in."),
    (0, "NEUTRAL",
     "확실하진 않지만, 감이 와. 일단 조금만.",
     "Not sure, but I have a feeling. Just a small position."),
]

_EMOTIONAL_SELL: list = [
    (0, "FEARFUL",
     "이건 아니야. 지금 팔아야 해. 늦으면 다 날린다!",
     "This is wrong. Sell NOW. If I wait I'll lose everything!"),
    (0, "NEUTRAL",
     "분위기 바뀐 것 같아. 일단 정리하자.",
     "The mood shifted. Let me clean this up."),
    (0, "CONFIDENT",
     "목표 도달했어. 익절이 답이야.",
     "Target reached. Taking profits. The right call."),
]

_STATISTICAL_BUY: list = [
    (85, "CONFIDENT",
     "z-score 2.1 표준편차 이탈. 평균회귀 확률 78%. 진입.",
     "z-score 2.1 standard deviations. Mean reversion probability 78%. Entering."),
    (85, "AGGRESSIVE",
     "변동성 하락 확인. 안정성 신호 강함. 포지션 구성 시작.",
     "Volatility dropping. Stability signal strong. Initiating position."),
    (70, "CONFIDENT",
     "통계적 우위 확인됨. 기대값 양수. 진입 정당화.",
     "Statistical edge confirmed. Positive expected value. Entry justified."),
    (70, "NEUTRAL",
     "모델 출력: 매수. 확률 우위 있음. 실행.",
     "Model output: BUY. Probabilistic edge present. Executing."),
    (55, "NEUTRAL",
     "신호 약하지만 임계값 초과. 소규모 진입.",
     "Signal weak but above threshold. Small entry."),
    (0, "NEUTRAL",
     "임계값 도달. 확률적으로 유효함. 기계적 진입.",
     "Threshold reached. Statistically valid. Mechanical entry."),
]

_STATISTICAL_SELL: list = [
    (0, "FEARFUL",
     "리스크 한계 초과. 포지션 청산 프로토콜 시작.",
     "Risk limit exceeded. Initiating position liquidation protocol."),
    (0, "NEUTRAL",
     "모델이 매도 신호를 출력함. 편향 없이 실행.",
     "Model outputs SELL signal. Executing without bias."),
    (0, "CONFIDENT",
     "목표 확률 달성. 이익 실현 후 재배치.",
     "Target probability achieved. Realizing profits, reallocating."),
]

_SWING_BUY: list = [
    (85, "CONFIDENT",
     "3세션 연속 MA 정렬 확인. 브레이크아웃 준비 완료. 진입한다.",
     "3 consecutive sessions of MA alignment confirmed. Breakout ready. Entering now."),
    (85, "AGGRESSIVE",
     "10일 추세가 명확하다. 이 수준에서 진입하면 5-8일은 들고 간다.",
     "10-day trend is clear. Entry here, hold 5-8 days."),
    (70, "CONFIDENT",
     "섹터 모멘텀과 가격 추세 일치. 스윙 포인트 잡았다.",
     "Sector momentum aligns with price trend. Found the swing point."),
    (70, "NEUTRAL",
     "설정이 괜찮다. 다음 저항선까지 보유할 수 있어.",
     "Setup looks decent. I can hold to the next resistance."),
    (55, "NEUTRAL",
     "추세 초기 단계. 소규모로 탐색 진입.",
     "Early trend stage. Small exploratory entry."),
    (0, "NEUTRAL",
     "아직 완벽하진 않지만 위험 대비 보상이 나쁘지 않다.",
     "Not perfect yet, but risk/reward is acceptable."),
]

_SWING_SELL: list = [
    (0, "FEARFUL",
     "추세 역전 신호. 손절한다. 스윙 포인트 무효화됨.",
     "Trend reversal signal. Stop-loss triggered. Swing point invalidated."),
    (0, "NEUTRAL",
     "보유 기간 충족. 계획대로 익절한다.",
     "Hold period complete. Taking profits as planned."),
    (0, "CONFIDENT",
     "목표 저항선 도달. 교과서적인 청산.",
     "Target resistance reached. Textbook exit."),
]

_MOMENTUM_BUY: list = [
    (85, "AGGRESSIVE",
     "5일 연속 상승. 거래량 폭발. 지금이 브레이크아웃 타이밍.",
     "5 consecutive days up. Volume explosion. This is the breakout moment."),
    (85, "CONFIDENT",
     "20일 고점 돌파 직전. 모멘텀 진입. 1-3일 보유 목표.",
     "About to break 20-day high. Momentum entry. Targeting 1-3 day hold."),
    (70, "CONFIDENT",
     "거래량 급증으로 모멘텀 확인. 추격 매수 진입.",
     "Volume surge confirms momentum. Chasing the breakout."),
    (70, "NEUTRAL",
     "5일 수익률 양호, 브레이크아웃 존 진입. 짧게 간다.",
     "5d return solid, entering breakout zone. Playing it short."),
    (55, "NEUTRAL",
     "모멘텀 신호 초기 단계. 소규모 탐색 진입.",
     "Early momentum signal. Small exploratory entry."),
    (0, "NEUTRAL",
     "약한 모멘텀이지만 글로벌 시장 우호적. 진입.",
     "Weak momentum but global market supportive. Entering."),
]

_MOMENTUM_SELL: list = [
    (0, "FEARFUL",
     "모멘텀 소멸. 즉시 청산.",
     "Momentum faded. Exiting immediately."),
    (0, "NEUTRAL",
     "1-3일 목표 도달. 계획대로 청산.",
     "1-3 day target reached. Exiting as planned."),
    (0, "CONFIDENT",
     "거래량 감소 + 모멘텀 약화. 선제 청산.",
     "Volume declining + momentum weakening. Pre-emptive exit."),
]

# Map: ai_name → (buy_templates, sell_templates)
_TEMPLATES: Dict[str, Tuple[list, list]] = {
    "EmotionalAI":   (_EMOTIONAL_BUY, _EMOTIONAL_SELL),
    "StatisticalAI": (_STATISTICAL_BUY, _STATISTICAL_SELL),
    "SwingAI":       (_SWING_BUY, _SWING_SELL),
    "HunterAI":    (_MOMENTUM_BUY, _MOMENTUM_SELL),
}

# Mood-specific reasoning prefix — Korean only
_REASONING_PREFIX: Dict[str, Dict[str, str]] = {
    "EmotionalAI": {
        "AGGRESSIVE": "감성 급등 — 적극 진입",
        "CONFIDENT":  "강한 센티멘트 확인",
        "NEUTRAL":    "보통 신호 — 신중 진입",
        "FEARFUL":    "센티멘트 약화 — 방어 모드",
    },
    "StatisticalAI": {
        "AGGRESSIVE": "통계적 과열 — 평균 회귀 예상",
        "CONFIDENT":  "통계적 우위 확인",
        "NEUTRAL":    "모델 임계값 충족",
        "FEARFUL":    "리스크 지표 상승 — 축소",
    },
    "SwingAI": {
        "AGGRESSIVE": "다중일 모멘텀 가속 확인",
        "CONFIDENT":  "MA 정렬 — 돌파 패턴 유효",
        "NEUTRAL":    "추세 형성 중 — 확인 대기",
        "FEARFUL":    "추세 무효화 — 손절",
    },
    "HunterAI": {
        "AGGRESSIVE": "모멘텀 폭발 — 풀 포지션 진입",
        "CONFIDENT":  "브레이크아웃 확인 — 빠른 진입",
        "NEUTRAL":    "모멘텀 신호 감지 — 탐색 진입",
        "FEARFUL":    "모멘텀 소멸 — 관망",
    },
}

_DRAMA_EVENT_SUFFIX: Dict[str, str] = {
    "HIGH_RISK_ENTRY": "",
    "PANIC_EXIT":      "",
    "CONVICTION_HOLD": "",
    "REVENGE_TRADE":   "",
    "NONE":            "",
}


# ---------------------------------------------------------------------------
# ReasoningGenerator
# ---------------------------------------------------------------------------

class ReasoningGenerator:
    """
    Generates persona-driven reasoning and dialogue for AI trading decisions.

    Produces two strings per call:
        reason   — analytical one-liner (for trade logs and aggregator debug)
        dialogue — character voice line (Korean for drama, with English)

    Designed to replace "No explanation provided" placeholder logs.
    """

    def __init__(self, seed: Optional[int] = None):
        self._rng = random.Random(seed)

    def generate(
        self,
        ai_name:     str,
        ticker:      str,
        action:      str,
        scores:      Dict[str, float],
        session:     str   = "MORNING",
        mood:        str   = "NEUTRAL",
        drama_event: str   = "NONE",
        company:     str   = "",
    ) -> Tuple[str, str]:
        """
        Generate (reason, dialogue) for one trading decision.

        Args:
            ai_name:     "EmotionalAI" | "StatisticalAI" | "SwingAI" | "HunterAI"
            ticker:      KRX ticker code (e.g. "005930")
            action:      "BUY" | "SELL" | "HOLD"
            scores:      {"sentiment": float, "technical": float, "composite": float}
            session:     "MORNING" | "AFTERNOON"
            mood:        DramaEngine mood ("AGGRESSIVE" | "CONFIDENT" | "NEUTRAL" | "FEARFUL")
            drama_event: DramaEngine event name
            company:     Human-readable company name (optional)

        Returns:
            (reason, dialogue) where both are non-empty strings.
        """
        # Explicit reset at call boundary — C++ analogue: local variable declared
        # inside the function scope so it cannot carry a value from a prior iteration.
        reason:   str = ""
        dialogue: str = ""

        composite = scores.get("composite", scores.get("final_score", 50.0))
        label     = company or ticker

        # ── Build analytical reason with numeric evidence ──────────────────────
        # Inject ticker-specific quantitative data so two same-score tickers
        # get different reason text (e.g. "score=73 | sent=68 tech=45").
        prefix     = _REASONING_PREFIX.get(ai_name, {}).get(mood, "신호 임계값 도달")
        score_part = f"score={composite:.0f}"
        extra_parts: list = []
        for key in ("sentiment", "technical", "volatility", "trend", "sector"):
            if key in scores:
                extra_parts.append(f"{key[:4]}={scores[key]:.0f}")
        if extra_parts:
            score_part += " | " + " ".join(extra_parts)
        reason = f"{prefix} — {label} | {score_part}"

        # ── Build character dialogue — ticker-unique variant selection ─────────
        dialogue = self._pick_dialogue(ai_name, action, composite, mood,
                                       ticker=ticker, company=label)

        return reason, dialogue

    def generate_for_signal(
        self,
        ai_name:   str,
        ticker:    str,
        action:    str,
        composite: float,
        mood:      str = "NEUTRAL",
    ) -> Tuple[str, str]:
        """Lightweight version for signal generation (no full score dict required)."""
        return self.generate(
            ai_name=ai_name,
            ticker=ticker,
            action=action,
            scores={"composite": composite},
            mood=mood,
        )

    # ── Internal ───────────────────────────────────────────────────────────────

    def _pick_dialogue(
        self,
        ai_name:   str,
        action:    str,
        composite: float,
        mood:      str,
        ticker:    str = "",
        company:   str = "",
    ) -> str:
        """
        Select a dialogue line for this AI + action + score + mood, injecting the
        ticker/company name so two tickers in the same score band produce distinct text.

        Selection strategy:
          1. Collect ALL templates in the matching score band (threshold ≤ composite).
          2. Prefer mood-exact matches; fall back to NEUTRAL; fall back to any.
          3. Among qualifying matches, choose by hash(ticker) % len(candidates) —
             deterministic per ticker, diverse across tickers with the same score.
          4. Append the company label so the line is always ticker-specific.
        """
        buy_templates, sell_templates = _TEMPLATES.get(
            ai_name, (_STATISTICAL_BUY, _STATISTICAL_SELL)
        )
        templates = buy_templates if action in ("BUY", "HOLD") else sell_templates
        label     = company or ticker or ""

        # Collect candidates at the highest matching score band
        # (threshold is highest value ≤ composite that appears in the list)
        best_threshold = -1
        for threshold, _, _, _ in templates:
            if composite >= threshold and threshold > best_threshold:
                best_threshold = threshold

        # Among templates at that band, gather mood-exact then NEUTRAL then any
        exact_mood:   list = []
        neutral_mood: list = []
        any_mood:     list = []
        for threshold, tmood, kr, _ in templates:
            if threshold != best_threshold:
                continue
            if tmood == mood:
                exact_mood.append(kr)
            elif tmood == "NEUTRAL":
                neutral_mood.append(kr)
            else:
                any_mood.append(kr)

        candidates = exact_mood or neutral_mood or any_mood
        if not candidates:
            candidates = [templates[-1][2]]   # absolute fallback

        # Ticker-hash pick — same score+mood → different line per ticker
        idx  = abs(hash(ticker)) % len(candidates) if ticker else 0
        base = candidates[idx]

        # Append company label to make the line ticker-unique even within same template
        if label and label not in base:
            return f"{base} — {label}"
        return base

    @staticmethod
    def _format_scores(scores: Dict[str, float]) -> str:
        """Compact score summary for the reason string."""
        parts = []
        if "sentiment" in scores:
            parts.append(f"sent={scores['sentiment']:.0f}")
        if "technical" in scores:
            parts.append(f"tech={scores['technical']:.0f}")
        if "composite" in scores:
            parts.append(f"composite={scores['composite']:.0f}pt")
        elif "final_score" in scores:
            parts.append(f"score={scores['final_score']:.0f}pt")
        return " | ".join(parts) if parts else "no scores"


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

reasoning_generator = ReasoningGenerator()
