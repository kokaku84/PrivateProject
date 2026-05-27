# ML Phase 6 Step 4 — Threshold Recalibration Plan Review

**Date**: 2026-05-17  
**Codex session**: 019e33b7-14a3-71d1-a9a4-4d012f5caaa5  
**Model**: gpt-5.5 (tokens used: 16,611)

## Context

StatisticalAI Phase 6 Step 3 Challenger vs Champion comparison.
- Challenger: 46 features (4 new z-score features added to Champion's 36)
- Hold-out: 2024-11, 109 trades, 34.9% positive rate
- Champion: AUC=0.7027, Brier=0.2275
- Challenger: AUC=0.7161 (+0.0133), Brier=0.2416 (+0.0141 worse = 6.2% degradation)
- Challenger score distribution is shifted upward → threshold recalibration required

## Proposed Plan (reviewed)

1. Compute Challenger blended scores for all 109 hold-out trades
2. Sweep thresholds [0.30, 0.65, step=0.01]
3. Report n_trades, WR, total PnL%, Sharpe, Brier per threshold
4. Identify thr_match_n / thr_max_pnl / thr_max_sharpe
5. Compare Champion@0.42 vs Challenger@{recalibrated}
6. Promotion decision

---

## Codex Verdict: Q1 — Overfitting Risk (Threshold Tuning on Hold-out)

**Verdict: thr_max_pnl on hold-out is clearly test-set tuning — DO NOT use as primary criterion.**

Selecting thr_max_pnl from 2024-11 with only 109 trades and 36 threshold candidates is high overfitting risk. The selected threshold will likely fit monthly noise rather than a generalizable decision boundary.

**Recommended structure:**
1. `train`: Model training (unchanged train window)
2. `threshold calibration`: Generate out-of-sample predictions on separate validation months → select threshold there
3. `final hold-out`: 2024-11 used exactly once for final comparison

Key clarification: Threshold selection does NOT require reducing the training data window. The threshold calibration set uses out-of-sample predictions from a model already trained — not the training data itself.

**Recommended threshold hierarchy:**
- **Primary**: `Champion@0.42` vs `Challenger@thr_match_n` — most fair, no PnL optimization
- **Secondary**: `thr_max_sharpe` or `thr_target_trade_count` pre-selected on validation period (not hold-out)
- **Diagnostic only**: `thr_max_pnl` from 2024-11 — for reporting, excluded from promotion decision

`thr_match_n` is an excellent anchor: it matches Champion's trade budget without directly optimizing PnL, enabling an apples-to-apples comparison.

---

## Codex Verdict: Q2 — Sharpe Definition

**Verdict: Use daily aggregated Sharpe, not per-trade Sharpe.**

Per-trade samples are not IID. Multiple stocks entering on the same day share market/sector factors, creating correlation. Per-trade Sharpe over-weights high-trade-count days and underestimates actual daily PnL volatility.

**Recommended formula:**
```
daily_pnl = sum of trade PnL% per day
daily_sharpe = mean(daily_pnl) / std(daily_pnl)
```

**Caveat**: 22 trading days makes daily Sharpe highly unstable. Do not rely on a single number. Report alongside:
- max daily drawdown
- positive day ratio  
- worst day PnL
- bootstrap confidence interval

Per-trade Sharpe can remain as a secondary/supplementary metric in reports.

---

## Codex Verdict: Q3 — Promotion Criteria with Mixed Signals (AUC up, Brier worse)

**Verdict: Do NOT promote outright. Calibration correction required first.**

Interpretation of the divergence:
- **AUC improvement**: Challenger ranks positive trades above negative trades better (discrimination improved)
- **Brier degradation**: Challenger's raw probability values are further from true frequencies (calibration worsened)

The upward score distribution shift is a calibration signal, not a discrimination failure. Challenger is "better at picking winners, but overconfident/biased in its probability outputs."

The prior 5% Brier tolerance should not be relaxed mechanically. In threshold-based trading, a calibration shift directly changes trade count and risk exposure.

**Promotion path:**
If after recalibration, Challenger@thr_match_n shows:
- PnL, WR, daily Sharpe all better than Champion@0.42
- Trade count approximately equal
- worst-day / drawdown not worse
- Brier degradation explained as simple upward bias on calibration curve

→ Recommend **conditional promotion with calibration layer** or **shadow/paper trading promotion** (not full live promotion).

**Recommended additional step**: Apply Platt scaling, isotonic regression, or temperature scaling to Challenger scores, trained on validation period predictions. If AUC holds and Brier recovers → promotion case becomes much stronger.

---

## Summary

| Question | Codex Verdict |
|----------|--------------|
| Q1: Threshold tuning on hold-out | thr_max_pnl is test-set tuning — diagnostic only. Primary = thr_match_n. Secondary = validation-period-selected thr |
| Q2: Sharpe definition | Daily aggregated Sharpe. Per-trade is noisy and non-IID. Supplement with drawdown + bootstrap CI |
| Q3: Brier 6.2% worse + AUC improved | Miscalibration (not discrimination failure). Apply calibration layer (Platt/isotonic/temperature). Conditional or shadow promotion only — not full live promotion |

**Go/No-go on recalibration plan**: GO with modifications — use thr_match_n as primary, move thr_max_pnl to diagnostic, use daily Sharpe, and add calibration correction step before final promotion decision.
