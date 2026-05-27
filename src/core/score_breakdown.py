"""
ScoreBreakdown — per-ticker explainability record.

Every AI scoring call produces one ScoreBreakdown alongside the raw float.
The breakdown answers:
  WHY did this strategy assign this score?

Fields
------
  Component contributions (additive, sum ≈ raw_score):
    global_sentiment_contrib  — influence of US market index / sector sentiment
    sector_momentum_contrib   — KR sector multiplier boost
    price_momentum_contrib    — price trend / stability contribution
    volume_expansion_contrib  — volume trend contribution

  Qualitative narrative:
    positives  — human-readable reasons that support the score
    negatives  — risk factors that reduce confidence

  Decision label (set by TradingScheduler after min-max normalisation):
    "BUY"   — normalised score > 70
    "WATCH" — normalised score 40-70
    "AVOID" — normalised score < 40
"""

from dataclasses import dataclass, field
from typing import List


@dataclass
class ScoreBreakdown:
    # Identity
    ticker: str = ""
    strategy: str = ""

    # Quantitative component contributions
    global_sentiment_contrib: float = 0.0   # US market / sector sentiment
    sector_momentum_contrib: float = 0.0    # KR sector multiplier effect
    price_momentum_contrib: float = 0.0     # price trend / stability
    volume_expansion_contrib: float = 0.0   # volume trend

    # Qualitative narrative
    positives: List[str] = field(default_factory=list)
    negatives: List[str] = field(default_factory=list)

    # Debate fields — set by each AI's score_with_breakdown()
    confidence: float = 0.5   # AI's conviction in this signal [0, 1]
    reason: str = ""           # Primary one-line explanation for the debate log

    # Character voice line — set by each AI's score_with_breakdown()
    # Shown verbatim in the aggregator debate log and content output.
    dialogue: str = ""

    # Decision label — populated by scheduler after normalisation
    decision: str = "WATCH"

    # ── 다중TF / 보조지표 확장 필드 (디버깅 + 리포트용) ─────────────────────
    multi_tf_alignment: float = 0.5   # (weekly_tf + monthly_tf) / 2 평균 [0, 1]
    monthly_tf:         float = 0.5   # 월봉 TF 정렬 스코어 단독 [0, 1]
    fundamental_score:  float = 0.5   # PER/PBR 가치 스코어 [0, 1]
    cci14:              float = 0.0   # CCI-14 값 (±200 범위)
    rsi14:              float = 50.0  # RSI-14 값 (공유 캐시 기준)
