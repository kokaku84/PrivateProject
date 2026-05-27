# 4-AI Enhancement Plan
Generated: 2026-05-18 via Codex CLI (gpt-5.5, read-only sandbox)
Source: 9-month OOS validation (val_p8_*.db, AFTERNOON macro-fix applied)

---

## Performance Baseline

| AI | Trades | WR | AvgPnL% | TotalKRW | Status |
|----|--------|----|---------|---------|--------|
| StatisticalAI | 830 | 69.0% | +2.15% | +1,377,000 | Dominant |
| HunterAI | 48 | 77.1% | +1.72% | +99,400 | High WR, low count |
| EmotionalAI | 40 | 47.5% | +0.47% | +63,000 | Below breakeven WR |
| SwingAI | 34 | 50.0% | +1.98% | +64,000 | Severely underfiring |

---

## === StatisticalAI ===

**P1 (Highest-Leverage):** File: `src/strategies/statistical.py`, location: inference feature assembly / ML threshold evaluation.
Change: wire Phase 6 z-features into the regime ML input and retrain thresholds per regime, keeping current score formula unchanged.
Expected: +5-8% total PnL. Regression risk: Med.

**P2:** File: `src/strategies/statistical.py`, location: `_PULLBACK_BAND`.
Change: make band regime-adaptive: `risk_off=0.035`, `neutral=0.05`, `risk_on=0.06`; Expected: fewer late bear entries, similar trade count.

**P3:** File: `src/strategies/statistical.py`, location: regime ML thresholds.
Change: test `risk_off=0.58`, `neutral=0.43`, `risk_on=0.35`; Expected: protect bear PnL while allowing bull continuation trades.

**P4:** File: `src/strategies/statistical.py`, location: BEAR_LEADER block.
Change: keep RSI>85 block, but add `vol_s >= 0.75` override only when ML proba exceeds `risk_off + 0.08`; Expected: recover rare high-quality bear leaders.

**DO NOT TOUCH:**
- Current four-factor score weights (pullback 0.30 / bb 0.30 / rsi 0.20 / vol 0.20) are already producing dominant OOS contribution.
- Regime-based ML gating and BEAR_LEADER concept are validated by AUC=0.76 and high trade volume.

---

## === HunterAI ===

**P1 (Highest-Leverage):** File: `src/strategies/hunter.py`, location: ML gate / threshold constant.
Change: replace single `0.45` ML threshold with regime thresholds: `BULL=0.40`, `NEUTRAL=0.45`, `BEAR=0.52`; keep hard filters unchanged initially.
Expected: +20-35 trades. Regression risk: Low-Med.

**P2:** File: `src/strategies/hunter.py`, location: `OPENING_RVOL` activation.
Change: lower activation from `2.0x` to `1.6x`, but require `change_pct >= 3.5` when `rvol < 2.0`; Expected: more morning breakouts.

**P3:** File: `src/strategies/hunter.py`, location: 3/4 filter scoring branch.
Change: allow 3/4 pass to score `55-70` if missing filter is RSI only and ML proba >= regime threshold + 0.08; Expected: +15-25 trades.

**P4:** File: `src/strategies/hunter.py`, location: `CONSEC_DOWN_GATE`.
Change: override 2-down-day block when `gap >= gap_thresh + 1.0`, `vol_ratio >= 2.2`, and yangbong true; Expected: recover capitulation reversals.

**DO NOT TOUCH:**
- The four hard filters explain the high 77.1% win rate — do not relax them structurally.
- Regime gap thresholds (BEAR=4.0%, BULL=3.0%, NEUTRAL=3.5%) are directionally sound; tune around them, do not remove them.

---

## === SwingAI ===

**P1 (Highest-Leverage):** File: `src/strategies/swing.py`, location: regime score gates / SIDEWAYS cap.
Change: set `SIDEWAYS_SESSION_CAP=2`, `SIDEWAYS score_gate=58` (from 62), `BEAR score_gate=74` (from 78); leave BULL unchanged.
Expected: +40-70 trades. Regression risk: Med.

**P2:** File: `src/strategies/swing.py`, location: ML inference path.
Change: deploy AUC=0.57 model only as a soft veto — block borderline trades only when `score < gate + 5` and ML proba < 0.45; Expected: improve precision without killing count.

**P3:** File: `src/strategies/swing.py`, location: `DISPARITY_MAX`.
Change: make regime-adaptive: `BEAR=1.08`, `SIDEWAYS=1.10`, `BULL=1.13`; Expected: allow bull trend continuation otherwise hard-blocked.

**P4:** File: `src/strategies/swing.py`, location: scoring weights.
Change: shift `0.03` from `monthly_tf` weight to `conviction` in SIDEWAYS only; Expected: faster response to short-cycle setups.

**DO NOT TOUCH:**
- Multi-timeframe structure (weekly_tf + monthly_tf) is appropriate for swing entries.
- BULL `score_gate=0` should stay until trade count rises enough to isolate bad bull entries.

---

## === EmotionalAI ===

**P1 (Highest-Leverage):** File: `src/strategies/emotional.py`, location: NEUTRAL gate B / hype gate.
Change: lower `hype_input < 0.68` block to `0.60`, but require `us_sentiment >= 0.55` OR `local_s >= 0.55` as compensating condition.
Expected: +25-40 trades. Regression risk: Med.

**P2:** File: `src/strategies/emotional.py`, location: BULL ML gate.
Change: raise BULL ML threshold from `0.30` to `0.38` until AUC is measurable; Expected: reduce low-quality emotional entries.

**P3:** File: `src/strategies/emotional.py`, location: MORNING-only session logic.
Change: add late-morning confirmation window only for BULL/NEUTRAL when news_hype persists and gap does not fade; Expected: +10-20 trades.

**P4:** File: `src/strategies/emotional.py`, location: scoring weights.
Change: reduce `us_sentiment` from `0.50` to `0.42`, increase `local_s`/lagging bonus share; Expected: better Korea-specific signal alignment.

**DO NOT TOUCH:**
- `INVERSE_ETF_ONLY` under panic extreme (_PANIC_EXTREME=0.35) is a useful risk partition — do not raise threshold.
- Keep the 9-gate framework — relax the most restrictive gates one at a time, never bulk-remove.

---

## === CROSS-CUTTING (all 4 AIs) ===

Wire Phase 6 z-features into every strategy's inference path before more hand-tuning. The biggest system-level gain is likely better regime-normalized ML calibration, not another static threshold sweep. Use walk-forward per-regime threshold search with the same 9-month OOS protocol and report PnL, trade count, WR, max drawdown, and turnover after costs.

---

## === EXECUTION ORDER ===

1. **SwingAI** — lowest count, obvious underfiring, cheap parameter changes likely produce the largest trade-count lift
2. **HunterAI** — high WR means controlled threshold relaxation has strong upside per backtest hour
3. **StatisticalAI** — already strong; improve carefully after weaker AIs stop starving
4. **EmotionalAI** — weakest signal quality and insufficient AUC, tune last and require stricter cost-aware validation
