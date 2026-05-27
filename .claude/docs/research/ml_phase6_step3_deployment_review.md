# ML Phase 6 Step 3 Deployment Review — Codex Consultation

**Date:** 2026-05-17
**Topic:** Champion/challenger deployment plan for StatisticalAI z-score feature model
**Method:** Codex CLI (read-only, full-auto, stdin-piped)
**Tokens used:** 22,522

---

## Overall Verdict: Conditional-Go

Codex verdict: model performance signal is positive, but **live deployment as-is is No-Go**.
The most critical finding: `ModelRegistry` (data/models/) and live `ml_signal_filter.py` (data/ml/)
are TWO DIFFERENT serving paths. The live feature extractor does not compute z-features.

---

## Q1 — Model Date for Challenger

**Verdict: Neither "202607b" nor "202608" is appropriate.**

- `202607b`: Does NOT match regex `\d{6}` — ignored by ModelRegistry entirely
- `202608`: WOULD match and would be auto-selected as "latest" = automatic unintended promotion

**Recommendation:**
- Store challenger outside ModelRegistry auto-scan scope:
  - `data/models/challengers/xgb_StatisticalAI_202608.pkl` (subdirectory)
  - OR `data/models/xgb_StatisticalAI_202607_challenger.pkl` (suffix breaks \d{6} match)
  - OR add `status=challenger/champion` metadata to registry
- Do NOT put challenger in the same path as champion until promotion decision is finalized.

---

## Q2 — Hold-Out vs Walk-Forward Sufficiency

**Verdict: Separate true hold-out IS required. Walk-forward alone is not sufficient for promotion.**

Reasons:
- All 9 months used in fold generation — no true future hold-out exists
- Smallest per-fold deltas (+0.0014, +0.0024) are noise-level
- Relaxing the +0.015 criterion AND skipping hold-out is double over-tuning risk

**Recommendation:**
- Reserve last 1-2 months as absolute hold-out (not touched during walk-forward)
- Walk-forward = model selection evidence
- Hold-out = promotion gate
- Both must pass before champion replacement

---

## Q3 — Live Deployment Safety

**Verdict: Current state is No-Go for live deployment. Three mandatory pre-flight items.**

1. **Add z-feature computation to `ml_signal_filter._extract_features()`**
   - Same rolling window definition, same [-5, +5] clip, same NaN handling as training
   - Define explicit policy for when 20d/60d history is insufficient
   - Validate that retail/foreign/gap source values match training data definition

2. **Add feature schema validation**
   - Compare model's `feature_names_in_` vs live dict keys before inference
   - Log: missing features, extra features, dtype mismatches, NaN rates, clip violations
   - If z-feature is missing: do NOT silently fall back to 0.0 — warn or fail-closed

3. **Threshold recalibration required**
   - Existing thresholds 0.42 / 0.55 were calibrated on old model
   - New feature set changes probability distribution
   - Recalibrate using hold-out: AUC, precision, trade count, expected return, drawdown, calibration curve

---

## Q4 — Sensitivity Check (val_p5 + val_p6 combined)

**Verdict: b) Optional and recommended but NOT a promotion blocker.**

- Promotion blockers: true hold-out + live feature parity + threshold calibration
- Sensitivity check: supplementary evidence for phase artifact contamination
- Exception: if hold-out performance is borderline, sensitivity check results should factor into promotion decision

---

## Q5 — Feature Ordering and Backward Compatibility

**Verdict: z=0.0 fallback is WRONG. Must use NaN.**

- z-score 0.0 = "at-mean normal observation" — semantically different from missing
- Passing 0.0 for missing z-features causes model to interpret it as "neutral signal" rather than "unknown"
- `MLEnsemble.predict()`'s `features.get(f, 0.0)` default is dangerous for z-features

**Recommendation:**
- If z-score can be computed: use actual value
- If history insufficient or source data missing: use `np.nan`
- XGB/LGBM native NaN handling must be consistent between training and inference
- Change `features.get(f, 0.0)` for z-features to `features.get(f, np.nan)` or add schema validation

**Backward compatibility:**
- Old model (41 features): inference with old 41-feature schema only
- New model (45 features): 45-feature schema required, no silent z=0.0 fallback
- These two paths must not be mixed

---

## Promotion Decision: +0.0112 delta with 5/5 fold consistency

**Codex verdict: Sufficient for Challenger registration, NOT sufficient for Champion replacement.**

| Action | Decision |
|--------|----------|
| Register as challenger | Go |
| Replace champion | Conditional-Go |
| Live auto-deployment | No-Go until all 7 conditions met |

Rationale: 5/5 fold consistency is a strong signal, but some improvements are noise-level.
Relaxing the +0.015 criterion requires compensating with a true hold-out gate.

---

## New Concerns Raised by Codex

1. **Dual serving architecture is the biggest operational risk**: `data/models/` vs `data/ml/` split means training improvements may never reach live inference without explicit sync
2. **Training/live feature drift**: Separate feature computation code paths will diverge repeatedly — unified feature computation function is needed
3. **Lookahead contamination risk**: z-score rolling windows must be verified to use only entry-time data (no post-entry data leakage)
4. **Promotion metric narrowness**: "no regression in trade count" is insufficient — also need PnL, hit ratio, payoff ratio, drawdown, turnover
5. **Small sample slicing**: 830 trades is not large — need regime-slice (BULL/BEAR/SIDEWAYS) and per-AI performance analysis

---

## Final 7 Conditions for Champion Promotion + Live Deployment

1. Challenger stored outside ModelRegistry auto-scan path
2. Last 1-2 months true hold-out passed (AUC + calibration + PnL metrics)
3. `ml_signal_filter._extract_features()` updated with z-feature computation
4. `feature_names_in_` based schema validation added to inference path
5. Missing z-features use NaN, not 0.0 fallback
6. Threshold recalibrated on new model (0.42/0.55 are stale)
7. data/models/ and data/ml/ serving paths consolidated or explicit deployment switch added

Champion replacement and live deployment are blocked until ALL 7 conditions are met.
