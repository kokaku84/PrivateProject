# Strategy Expert Debate Report — 4 AI Traders
**Date**: 2026-04-28  
**Method**: Delphi + NGT + Devil's Advocate (structured, max 2 rounds)  
**Scope**: `src/strategies/` — emotional.py / statistical.py / swing.py / hunter.py

---

## Phase 0: Agenda & Panel Setup

### Evaluation Criteria

| Criterion | Weight |
|-----------|--------|
| Signal logic correctness (lookhead, data leakage) | 30% |
| Score formula consistency (calculate_score vs score_with_breakdown) | 20% |
| Regime adaptability | 20% |
| Code maintainability / refactorability | 15% |
| Risk management integration | 15% |

### Expert Panel (6 members)

| # | Role | Perspective |
|---|------|-------------|
| P1 | Quantitative Analyst | Signal validity, backtesting methodology |
| P2 | Software Architect | Code structure, maintainability, race conditions |
| P3 | Risk Manager | Drawdown, exposure concentration, tail risk |
| P4 | Behavioral Finance Specialist | EmotionalAI sentiment logic validity |
| P5 | Korean Market Specialist | KRX-specific logic, KOSPI reclass, morning auction |
| P6 | Devil's Advocate (DA) | Structural opposition, stress-tests every consensus |

**Rules**:
- Phase 1: All panelists write independent analyses before seeing others' views (NGT)
- Phase 2: Structured debate, maximum 2 rounds (prevent DoT groupthink)
- Minority opinions protected — all dissents recorded in final report
- Orchestrator (Claude): Process manager in Phase 1-2, integrator in Phase 3

---

## Phase 1: Independent Parallel Analysis

### P1 — Quantitative Analyst

**EmotionalAI** ★★★☆☆ (3/5)
- Sentiment → price is qualitative; no statistical validation of hype_input thresholds (0.35, 0.65)
- LONG/INVERSE_ETF_ONLY regime switch is binary; no graceful degradation at boundary
- `_EmoRegimeParams` dataclass declared but disconnected from actual scoring — **dead code bug**
- MORNING-only restriction appropriate for KRX open volatility

**StatisticalAI** ★★★★☆ (4/5)
- Pullback + BB + RSI + Volume z-score combination is sound mean-reversion logic
- BB_LOWER_BREAK/APPROACH/MA20_NEARBY blocked after 3-year empirical test = **rigorous methodology**
- Critical bug: `calculate_score` weights `0.60/0.20/0.20` vs `score_with_breakdown` weights `0.45/0.15/0.15/0.25` — dual code paths produce different signals
- Bear Market Leader Mode (gidx<0.65 → momentum) is **strategy identity collision** — mean-reversion AI doing momentum

**SwingAI** ★★★★☆ (4/5)
- Multi-TF alignment (daily/weekly/monthly) is theoretically sound for 5-10 day holds
- 6 overrides (PEAD, 52W_HIGH, BB_REBOUND, MA20_BOUNCE, NR7-disabled, TIGHT_BASE-disabled) well-structured
- KOSPI reclassification logic duplicated in 7 locations — maintenance time bomb
- `_SWING_REGIME_PARAMS` table (BULL/SIDEWAYS/HIGH_VOL/BEAR) is well-designed

**HunterAI** ★★★★★→★★★☆☆ (5→3/5)
- Clean architecture: static pure functions `_get_prices`, `_compute_signals`, `_score_from_signals` — exemplary
- **Critical structural flaw**: 45-minute strategy validated with daily OHLCV = lookhead bias by construction
- 4 hard filters require ALL PASS → binary pass/fail; no graduated scoring for near-misses
- Gap-and-Lock, False-Lock assumptions not verified against KRX actual open patterns

### P2 — Software Architect

**EmotionalAI**: `_EmoRegimeParams` dataclass is dead code — instantiated but parameters never fed into scoring chain. Likely a refactor artifact. CRITICAL maintenance debt.

**StatisticalAI**: `_kospi_cache: dict = {}` is a **class variable**, not instance variable. Multi-threaded pipeline (4 AIs run concurrently) creates race condition. Must be `{}` in `__init__` or use `threading.Lock`.

**SwingAI**: KOSPI reclassification logic duplicated 7 times across file. Should be extracted to `_is_kospi_reclassified(ticker: str) -> bool`. File is 2,552 lines — approaching unmaintainable.

**HunterAI**: Best architecture of the four. Pure function separation enables easy unit testing. Single concern per function. Minor: RSI upper bound hardcoded as 85 in `_score_from_signals` but 88 dynamic in `score_with_breakdown`.

### P3 — Risk Manager

**Global gap across all 4 strategies**: No portfolio-level single-stock maximum exposure cap. Each AI independently sizes positions; if all 4 AIs converge on the same ticker (e.g., Samsung Electronics during strong momentum), total exposure 4× per-AI sizing. Per CLAUDE.md: "동일 종목에 복수 AI 동시 진입 허용" — this is intentional but **unguarded**.

**EmotionalAI**: Override conditions (RETAIL_CAPITULATION, NEWS_SHOCK, SHORT_SQUEEZE) completely bypass regime gate. In INVERSE_ETF_ONLY regime, a NEWS_SHOCK override can force LONG on non-ETF stocks. Risk management circumvented by design.

**StatisticalAI**: Bear Market Leader Mode abandons mean-reversion defensive posture and goes momentum in bear market — **highest drawdown risk combination** (momentum + bear = trend-following into decline).

**SwingAI**: 5-10 day hold with 8% drawdown threshold. If pipeline runs MORNING-only and AFTERNOON session is skipped, 5-day holding positions may gap through stop-loss overnight. Stop enforcement mechanism unclear.

**HunterAI**: 45-minute time cut is risk positive, but daily OHLCV validation means the 45-min stop never backtested on intraday data.

### P4 — Behavioral Finance Specialist

**EmotionalAI design is conceptually valid** for Korean retail market:
- Korea has highest retail participation ratio among developed markets (~70% of volume)
- hype_input (social media sentiment) does affect short-term KRX price action
- News shock responses in KRX are faster and more extreme than in US markets
- MORNING auction sensitivity is well-calibrated

**However**: The sentiment → score mapping lacks non-linear calibration. Human mood follows sigmoid-like responses to sentiment extremes, not linear. Current linear mapping underweights extreme sentiment signals.

**EmotionalAI Override critique**: SHORT_SQUEEZE detection in KRX context is questionable — short selling is restricted on many KOSPI stocks, so squeeze dynamics differ fundamentally from US markets.

### P5 — Korean Market Specialist

**EmotionalAI morning auction logic**: Excellent KRX adaptation. MORNING-only with auction sensitivity is appropriate. `기관/외국인` (institutional/foreign) flow at open is dominant KRX pattern.

**KOSPI reclassification in SwingAI**: The 7-duplicate logic IS correct for KRX specifics — KOSPI200 vs KOSDAQ classification affects liquidity assumptions. But 7 duplications are inexcusable; the logic itself should be centralized in `src/data/loaders/korea_universe.py`.

**HunterAI 4 filters vs KRX**: Volume ≥3×, price ≥+5%, RSI∈[60,85], 양봉(white candle) — these filters are designed for US momentum patterns. In KRX:
- ±30% daily price limit makes vol spikes different in character
- Upper circuit (상한가) stocks invalidate RSI[60,85] assumption
- 양봉 requirement misses gap-up opens that close slightly red (still strong momentum day)

**StatisticalAI BB/MA signals blocked**: Agree with blockage decision. KRX mean-reversion signals have much shorter half-lives than US due to retail panic cycles.

### P6 — Devil's Advocate

**Challenge 1 — HunterAI 4 filters are independent signals?**
P1 claims they are complementary. I challenge: vol≥3× AND price≥+5% AND RSI≥60 are NOT independent. They are three measurements of the SAME underlying phenomenon (momentum breakout). The joint probability is not `P(A)×P(B)×P(C)` — these are strongly correlated, so the filter appears more selective than it is. The effective sample size after filtering may be too small for reliable backtesting.

**Challenge 2 — StatisticalAI signal deletion methodology**
P1 praises the 3-year empirical blocking. I challenge: what is the residual sample density after deleting 3 signals? If BB_LOWER_BREAK was triggering 40% of entries, deletion reduces sample by 40%. The remaining 60% may not be representative of general market conditions — we are selecting on surviving signals, not all signals.

**Challenge 3 — EmotionalAI Override bypass**
P3 says overrides bypass risk management. P4 defends overrides as behaviorally valid. I challenge: can we have BOTH? A "softened override" (increase position limit by 50% rather than full gate bypass) preserves behavioral signal while maintaining risk guardrails.

---

## Phase 2: Structured Debate (Round 1)

### Debate Point A: HunterAI — Are the 4 filters independent signals?

**P1 (Quantitative) initial**: RSI is lagging indicator, volume is coincident, price is leading — three different time domains, therefore semi-independent.

**P6 (DA) challenge**: Semi-independent ≠ independent. Show the pairwise correlation of filter trigger dates in backtest history.

**P1 response**: Accepts the challenge. Without intraday data, cannot verify. Downgrades HunterAI from ★5 to ★3. Gap-and-Lock assumption also unverifiable on daily OHLCV.

**P5 (KR Market) joins DA**: Adds 양봉 requirement as additional dependency issue (same momentum phenomenon, different measurement).

**→ CONVERGENCE Round 1**: HunterAI filter independence NOT established. Lookhead bias from daily OHLCV + unverified KRX gap patterns = structural validity concern. **Priority: P0 fix before next backtest run.**

### Debate Point B: StatisticalAI — Is signal deletion methodology sound?

**P1 (Quantitative) initial**: 3-year empirical blocking based on negative EV is correct scientific approach.

**P6 (DA) challenge**: Survivorship in remaining signals — what is post-deletion sample density?

**P3 (Risk) supports P6**: If sample too thin, backtest confidence intervals widen; strategy may be overtune-sensitive.

**P1 response**: Methodology is sound but P6's concern about residual density is valid. Recommend verification: count post-deletion signal occurrences in `data/regime_test_months.md` validation months.

**P4 (Behavioral) mediation**: The bear→momentum mode switch (Bear Market Leader Mode) is more concerning than signal deletion. Identity switch mid-strategy is a behavioral paradox — the AI "forgets" its core competence under stress.

**→ CONVERGENCE Round 1**: Signal deletion methodology VALID. Residual density verification NEEDED (medium priority). Bear Market Leader Mode = high-risk identity conflict requiring architectural decision.

### Debate Point C: EmotionalAI Override — full bypass vs soft override

**P3 (Risk) initial**: Override completely bypasses regime gate → unacceptable in risk management framework.

**P4 (Behavioral) defends**: Override responds to genuine market dislocations (capitulation, news shock). Removing them reduces alpha in exactly the moments they matter most.

**P5 (KR Market) supports P4**: Korean market overrides are MORE necessary than US due to retail panic extremes. Blocking overrides during capitulation is anti-alpha.

**P6 (DA) proposes synthesis**: Soft override — trigger the override but cap position size at 50% of normal rather than bypassing regime gate entirely.

**P3 accepts synthesis**: Soft override resolves risk concern while preserving behavioral signal. Position size cap is a guardrail, not a veto.

**→ CONVERGENCE Round 1**: Override KEEPS behavioral logic but changes gate bypass → position size cap (50%). Implement as `OVERRIDE_POSITION_MULTIPLIER = 0.5` in EmotionalAI.

**Round 2: Skipped — all three debate points reached consensus in Round 1.**

---

## Phase 3-4: Integrated Verdict

### Consensus Items (10 unanimous)

| # | Finding | Severity |
|---|---------|----------|
| C1 | HunterAI daily OHLCV for 45-min strategy = structural lookhead bias | CRITICAL |
| C2 | StatisticalAI `calculate_score` vs `score_with_breakdown` weight mismatch (0.60 vs 0.45) | HIGH |
| C3 | `_kospi_cache: dict = {}` class variable race condition in StatisticalAI | HIGH |
| C4 | `_EmoRegimeParams` dataclass dead code in EmotionalAI | MEDIUM |
| C5 | SwingAI KOSPI reclassification duplicated 7 times | MEDIUM |
| C6 | No portfolio-level single-stock exposure cap across all 4 AIs | HIGH |
| C7 | StatisticalAI Bear Market Leader Mode (mean-reversion → momentum flip) is strategy identity conflict | HIGH |
| C8 | HunterAI RSI upper bound 85 (hard) vs 88 (dynamic) inconsistency | LOW |
| C9 | EmotionalAI Override gate bypass → change to position size cap (50%) | MEDIUM |
| C10 | SwingAI file 2,552 lines — approaching unmaintainable; refactor extraction needed | LOW |

### Contested Issues — Final Verdicts

| Issue | Verdict | Dissent |
|-------|---------|---------|
| HunterAI 4 filters independence | NOT established on daily OHLCV. Intraday data required for validation. | P2 (arch): Code quality remains exemplary regardless |
| StatisticalAI signal deletion | Methodology VALID. Residual density verification required before relying on signal stats. | None |
| EmotionalAI Override | Retain behavioral logic; convert gate bypass → 50% position size cap. | P4: Prefers 75% cap to preserve more alpha |

### Minority Opinions (Protected Record)

| # | Panelist | Opinion |
|---|----------|---------|
| M1 | P4 (Behavioral) | EmotionalAI Override cap should be 75%, not 50%. KRX extreme moments have outsized returns. |
| M2 | P5 (KR Market) | HunterAI 양봉 filter should be replaced with "close > open OR gap-up > +3%" to capture KRX gap dynamics. |
| M3 | P6 (DA) | Bear Market Leader Mode should be removed entirely, not just documented as "identity conflict." A strategy that switches core logic under stress cannot be reliably backtested. |
| M4 | P1 (Quant) | StatisticalAI BB signals should be moved to a separate "experimental" path rather than hard-blocked, to allow future revalidation when market regime changes. |
| M5 | P3 (Risk) | Portfolio exposure cap should be implemented at pipeline level (src/engine/pipeline.py), not at individual strategy level. |
| M6 | P2 (Arch) | SwingAI 2,552-line file should be split into core + overrides + regime modules before any new feature addition. |
| M7 | P5 (KR Market) | `_kospi_cache` race condition (C3) should use `functools.lru_cache` with `maxsize=None` rather than manual dict + lock. |

---

## Recommended Action Plan

### P0 — Critical (Fix Before Next Backtest)

| ID | Action | File | Owner |
|----|--------|------|-------|
| A01 | Unify weight constants: create `SCORE_WEIGHTS` dict used by both `calculate_score` and `score_with_breakdown` | `statistical.py` | StatisticalAI |
| A02 | Fix `_kospi_cache` → move to `__init__` as instance variable or add `threading.Lock` | `statistical.py` | StatisticalAI |
| A03 | Document HunterAI daily OHLCV limitation; add comment block warning about lookhead bias; disable in live mode until intraday data available | `hunter.py` | HunterAI |

### P1 — High Priority (This Sprint)

| ID | Action | File | Owner |
|----|--------|------|-------|
| A04 | Add portfolio-level exposure cap in pipeline: if ticker already held by 2+ AIs, reject additional entries | `pipeline.py` | Pipeline |
| A05 | Change EmotionalAI override: replace regime gate bypass with `OVERRIDE_POSITION_MULTIPLIER = 0.5` | `emotional.py` | EmotionalAI |
| A06 | Remove/isolate Bear Market Leader Mode from StatisticalAI or extract to separate strategy module | `statistical.py` | StatisticalAI |
| A07 | Remove `_EmoRegimeParams` dead code or connect it to the scoring chain | `emotional.py` | EmotionalAI |

### P2 — Medium Priority (Next Sprint)

| ID | Action | File | Owner |
|----|--------|------|-------|
| A08 | Extract `_is_kospi_reclassified(ticker) -> bool` function; replace 7 duplicate blocks | `swing.py` | SwingAI |
| A09 | Unify HunterAI RSI upper bound: pick 85 OR 88, apply consistently in both code paths | `hunter.py` | HunterAI |
| A10 | Verify StatisticalAI post-deletion signal density in regime_test_months.md validation set | `statistical.py` | Backtest |
| A11 | Sentiment mapping in EmotionalAI: evaluate sigmoid vs linear for hype_input→score | `emotional.py` | EmotionalAI |

### P3 — Low Priority / Tech Debt

| ID | Action | File | Owner |
|----|--------|------|-------|
| A12 | Split `swing.py` (2,552 lines) into `swing_core.py` + `swing_overrides.py` + `swing_regime.py` | `swing.py` | SwingAI |
| A13 | Move KOSPI reclassification logic to `korea_universe.py` (single source of truth) | `korea_universe.py` | Data Layer |
| A14 | Validate HunterAI 4 filters with intraday (1-min or 5-min) OHLCV when data becomes available | `hunter.py` | Research |

---

## Strategy Scoreboard (Final)

| Strategy | Score | Reliability | Key Strength | Key Risk |
|----------|-------|-------------|--------------|----------|
| EmotionalAI | ★★★☆☆ | Medium | KRX retail behavior capture | Override bypass, dead code |
| StatisticalAI | ★★★★☆ | Medium-High | Empirical signal validation | Weight mismatch, identity flip |
| SwingAI | ★★★★☆ | Medium-High | Multi-TF regime adaptation | Duplication, file size |
| HunterAI | ★★★☆☆ | Medium | Clean architecture | Lookhead bias, filter co-linearity |

---

## Debate Limitations

1. **No intraday data**: HunterAI 45-min logic cannot be properly evaluated without 1-min/5-min OHLCV
2. **Static code review**: No actual backtest runs performed during this debate; all findings are structural/logical
3. **KRX data availability**: Some KRX-specific claims (gap dynamics, short restrictions) not empirically verified
4. **Sentiment data quality**: EmotionalAI scoring depends entirely on hype_input quality; not evaluated here
5. **Panel bias**: DA role held by single panelist (P6); structural opposition may be insufficient for complex issues

---

*Generated by Claude Code structured debate — Phase 0-4 Delphi/NGT/DA methodology*  
*Panelists: P1 Quantitative Analyst, P2 Software Architect, P3 Risk Manager, P4 Behavioral Finance, P5 Korean Market, P6 Devil's Advocate*  
*Round 2 skipped — all contested issues converged in Round 1*
