# SURVIVAL_PICK Refactor Design — Codex Consultation Result
*Generated: 2026-05-21 | Tokens used: 23,964*

---

## 1. Module Structure (Codex Recommendation)

**추천 배치:**
```
src/core/ai/emotional_regime.py      # existing: regime enum/levers/classifier
src/core/ai/emotional_survival.py    # NEW: EmotionalAI SURVIVAL_PICK regime handlers
src/core/ai_trader.py                # orchestration only: generic gate/capital/executable check
```

**`src/strategies/emotional_survival.py` 비추천 이유:**
- 이 로직은 전략 점수 생성이 아닌 `ai_trader.py`의 fallback execution-selection 단계
- `EmotionalRegime`와 강하게 결합되어 있어 `src/core/ai/` 소속이 더 적합

**`ai_trader.py`에는 다음만 남긴다:**
- SURVIVAL 대상 AI 확인 (`_SURVIVAL_AIs`)
- `global_index >= 0.45` gate
- shared AI capital 기반 `_max_affordable`
- executable BUY 존재 여부 확인
- INVERSE 제외한 `_genuine` 구성
- EmotionalAI면 `select_emotional_survival_picks(...)` 호출
- 나머지 AI면 generic `max(raw_score)`

---

## 2. Data Classes

```python
# src/core/ai/emotional_survival.py
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from src.core.ai.emotional_regime import EmotionalRegime


PriceGetter = Callable[[str], float]
FlowLoader = Callable[[str], dict[str, dict[str, Any]] | None]


@dataclass(frozen=True)
class SurvivalContext:
    ai_name: str
    global_index: float
    market_20d_return: float | None
    max_affordable: float
    backtest_date: str
    settings: Any


@dataclass
class BonusBreakdown:
    obv_divergence: float = 0.0
    tv_ratio: float = 0.0
    foreign_3d: float = 0.0
    herding_consensus: float = 0.0

    @property
    def total(self) -> float:
        return (
            self.obv_divergence
            + self.tv_ratio
            + self.foreign_3d
            + self.herding_consensus
        )


@dataclass
class SurvivalCandidate:
    signal: Any
    ticker: str
    raw_score: float
    last_price: float
    bonuses: BonusBreakdown = field(default_factory=BonusBreakdown)

    @property
    def ranking_score(self) -> float:
        return self.raw_score + self.bonuses.total
```

---

## 3. Function Signatures

### Generic Dispatch

```python
def select_emotional_survival_picks(
    candidates: Sequence[SurvivalCandidate],
    ctx: SurvivalContext,
    market_data: Mapping[str, pd.DataFrame],
    regime: EmotionalRegime,
    load_flow_prev: FlowLoader,
) -> list[SurvivalCandidate]:
    """Return selected EmotionalAI survival candidates in deterministic order."""
```

**중요 — P15 guard는 enum BULL(gidx>=0.70)이 아닌 gidx>=0.65 기준:**
```python
def select_emotional_survival_picks(...):
    if is_bull_survival_guard_active(ctx):   # gidx>=0.65 OR m20d>3%
        return handle_emotional_bull_survival(...)
    if ctx.global_index < 0.55:
        return handle_emotional_bear_survival(...)
    return handle_emotional_neutral_survival(...)
```

### Regime Handlers

```python
def handle_emotional_bear_survival(
    candidates: Sequence[SurvivalCandidate],
    ctx: SurvivalContext,
    market_data: Mapping[str, pd.DataFrame],
    load_flow_prev: FlowLoader,
) -> list[SurvivalCandidate]:
    """Apply BEAR-only bonuses (OBV/tv_ratio/foreign_3d/herding) and optional P46 second pick."""


def handle_emotional_neutral_survival(
    candidates: Sequence[SurvivalCandidate],
    ctx: SurvivalContext,
) -> list[SurvivalCandidate]:
    """Select max raw_score only. No EmotionalAI-only bonus."""


def handle_emotional_bull_survival(
    candidates: Sequence[SurvivalCandidate],
    ctx: SurvivalContext,
    market_data: Mapping[str, pd.DataFrame],
) -> list[SurvivalCandidate]:
    """Apply P15 RSI guard, then select max raw_score."""
```

### Utility Extractors

```python
def get_rsi_14(ticker: str, market_data: Mapping[str, pd.DataFrame]) -> float:
    """Return RSI14, fallback 50.0 exactly as old inline code."""


def calculate_obv_divergence_bonus(df: pd.DataFrame) -> float:
    """Preserve +15/+6 5-day OBV divergence math exactly."""


def calculate_tv_ratio_bonus(df: pd.DataFrame) -> float:
    """Preserve P51: >3.0 +8, >2.0 +5."""


def calculate_foreign_3d_bonus(
    ticker: str,
    backtest_date: str,
    load_flow_prev: FlowLoader,
) -> float:
    """Preserve P55 3-day-ish D-1..D-7 accumulation and break behavior."""


def calculate_herding_consensus_bonus(
    ticker: str,
    backtest_date: str,
    load_flow_prev: FlowLoader,
) -> float:
    """Preserve P62 same-day all-buy +12 / all-sell -10."""


def apply_survival_pick_mutation(
    candidate: SurvivalCandidate,
    reason: str,
) -> None:
    """Set normalized_score=70.0, reason, confidence=0.3, breakdown fields.
    
    Note: intentionally mutates existing Signal objects to preserve current behavior.
    Do NOT convert to immutable return until all downstream consumers are updated.
    """
```

---

## 4. Migration Steps (4-step, each independently verifiable)

**Step 1:** `src/core/ai/emotional_survival.py` 생성 — dataclasses, extractors, handlers 추가. 아직 ai_trader.py에 연결 안 함. 고정 DataFrame으로 extractor 수학 unit test.

**Step 2:** 현재 `ai_trader.py` SURVIVAL_PICK 블록에 대한 characterization test 추가. 동일 입력(signals/market_data/settings) → 동일 selected ticker(s), normalized_score=70.0, reason, confidence, P46 second pick 검증.

**Step 3:** `ai_trader.py`의 EmotionalAI branch만 `select_emotional_survival_picks(...)` 호출로 교체. StatisticalAI/HunterAI는 generic `max(raw_score)` 경로 유지.

**Step 4:** 각 단계 후 9개월 백테스트 실행. JSONL decision log에서 chosen ticker 시퀀스, second-pick 시퀀스, bonus total, 최종 equity 비교. Step 3은 ticker-identical 확인 후 accept.

---

## 5. Behavior-Preservation Test Pattern

```python
def test_emotional_survival_refactor_same_best_ticker(snapshot_case):
    old_signals = deepcopy(snapshot_case.signals)
    new_signals = deepcopy(snapshot_case.signals)

    run_old_survival_block(old_signals, snapshot_case)
    run_new_survival_block(new_signals, snapshot_case)

    old_picks = [
        s.ticker for s in old_signals
        if s.normalized_score == 70.0 and "SURVIVAL_PICK" in s.reason
    ]
    new_picks = [
        s.ticker for s in new_signals
        if s.normalized_score == 70.0 and "SURVIVAL_PICK" in s.reason
    ]

    assert new_picks == old_picks
```

**필수 fixture 케이스:**
- `gidx=0.44`: SURVIVAL_PICK 발동 안 함 (< 0.45 gate)
- `gidx=0.50`: BEAR bonuses + optional P46
- `gidx=0.60`: NEUTRAL raw-only
- `gidx=0.66`: P15 RSI guard (enum NEUTRAL이지만 BULL guard 발동)
- `gidx=0.72`: BULL RSI guard (enum BULL)
- INVERSE sector 후보가 raw score 최고지만 반드시 제외
- executable BUY 이미 존재 → fallback 발동 안 함
- P46: _genuine 1개 (second-pick 없음) / 2개 / 3개

---

## 6. Decision Log JSONL Schema

```json
{
  "ts": "2026-05-21T09:05:00+09:00",
  "event": "SURVIVAL_PICK",
  "ai": "EmotionalAI",
  "regime": "BEAR",
  "global_index": 0.51,
  "market_20d_return": -0.012,
  "capital_scope": "AI_SHARED",
  "cash_before": 100000.0,
  "cash_after": 79000.0,
  "max_affordable": 28571.43,
  "has_executable_buy": false,
  "candidate_count": 5,
  "chosen_ticker": "005930",
  "chosen_raw_score": 14.2,
  "chosen_ranking_score": 37.2,
  "normalized_score": 70.0,
  "second_ticker": "000660",
  "bonuses": {
    "005930": {
      "obv_divergence": 15.0,
      "tv_ratio": 8.0,
      "foreign_3d": 0.0,
      "herding_consensus": 0.0,
      "total": 23.0
    }
  },
  "settings": {
    "EMO_SURVIVAL_OBV_RANKING_ENABLED": true,
    "EMO_SURVIVAL_TV_RATIO_ENABLED": true,
    "EMO_SURVIVAL_FOREIGN_3D_ENABLED": true,
    "EMO_SURVIVAL_HERDING_CONSENSUS_ENABLED": true,
    "EMO_SURVIVAL_BEAR_MULTI_ENABLED": true
  },
  "reason": "SURVIVAL_PICK MICRO_ENTRY"
}
```

**`capital_scope: "AI_SHARED"`** 명시 — future regime-level isolation 방지.

---

## 7. Side Effects To Watch

1. **동적 attribute `_p40_obv_bonus`**: 현재 `Signal` 객체에 동적으로 저장. 리팩토링 후 `BonusBreakdown`으로 캡슐화하되, ranking은 반드시 `raw_score + total_bonus` 유지.

2. **Bonus accumulation order**: OBV → tv_ratio → foreign_3d → herding 순서. 덧셈은 교환법칙이지만 디버깅/로깅 일관성을 위해 순서 유지.

3. **`EMO_SURVIVAL_OBV_RANKING_ENABLED=False`**: 현재 코드에서 이 플래그가 False이면 tv_ratio/foreign_3d/herding도 **전부 비활성화**됨 (nested 구조 때문). 이 동작을 그대로 보존할 것. 의도적 변경 아닌 이상 독립화 금지.

4. **`EMO_SURVIVAL_TV_RATIO_ENABLED`**: OBV만 제어하지 않음. tv_ratio만 제어.

5. **P15 guard threshold `gidx >= 0.65`**: `classify_emotional_regime()` BULL threshold(0.70)와 다름. dispatch 시 enum이 아닌 raw gidx 조건으로 체크.

6. **P46 second pick**: BEAR ranking 순서와 동일하게 정렬 후 2위 선택. raw score로만 선택하면 안 됨.

7. **FOREIGN_3D/HERDING**: 각각 snapshot 데이터를 별도로 로드. 동일 날짜 출력이 동일하다면 loader 공유 가능.

---

## 8. Anti-Patterns (하지 말 것)

- `BearSurvivalStrategy`, `BullSurvivalStrategy` 클래스 계층 도입 — 함수 3개면 충분
- BEAR/NEUTRAL/BULL cash bucket 생성 — EmotionalAI는 단일 자본 계정
- StatisticalAI/HunterAI를 EmotionalAI handler로 라우팅
- settings flag를 상수로 굳히거나 feature flag 제거
- SURVIVAL score를 70.0 외 값으로 normalize
- INVERSE 섹터 필터를 EmotionalAI에만 국한 — generic `_genuine` 구성의 일부
- 리팩토링 중 임계값 "수정" — `0.45`, `0.55`, `0.65`, RSI `60`, 모든 bonus 값은 byte-for-byte 동등
- score 정규화 전 ranking — ranking은 반드시 raw_score + BEAR-only bonus 기준

---

## Threshold Reference Table

| Condition | Value | Where used |
|-----------|-------|-----------|
| SURVIVAL gate | gidx >= 0.45 | before any SURVIVAL_PICK |
| BEAR bonus trigger | gidx < 0.55 | `_p42_bear_only` |
| BULL guard trigger | gidx >= 0.65 OR m20d > 3% | P15, independent of enum |
| EmotionalRegime.BEAR | gidx < 0.55 | classify_emotional_regime() |
| EmotionalRegime.NEUTRAL | 0.55 <= gidx < 0.70 | classify_emotional_regime() |
| EmotionalRegime.BULL | gidx >= 0.70 | classify_emotional_regime() |
