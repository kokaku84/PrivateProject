# AI Independence Audit — 4-AI Trading System
> Generated: 2026-05-20 | Audited by: general-purpose subagent + Codex gpt-5.5

## Background
- System: EmotionalAI / StatisticalAI / SwingAI / HunterAI — independent 4-AI traders
- Principle: Each AI operates independently, no cross-AI side effects allowed
- Trigger: P50 EmotionalAI 3-day hold change silently disabled HunterAI's TIME_CUT

---

## Violation Summary Table

| # | Violation | File:Line | Risk | True Violation? |
|---|-----------|-----------|------|-----------------|
| V1 | `simulate_emotional_exit()` shared by EmotionalAI + HunterAI; reads `EMO_MAX_HOLD_DAYS` which controls HunterAI TIME_CUT | execution_simulator.py:629-643 / pipeline.py:2823 | **HIGH** | YES |
| V2 | Same shared function reads `EMO_WILLIAMS_EXIT_ENABLED`, `EMO_PRE_EOD_LOCK_ENABLED`, `EMO_BIG_WINNER_TIGHTEN_ENABLED` for HunterAI calls too | execution_simulator.py:698,651,762 | **HIGH** | YES |
| V3 | `MANDATORY_CLOSE_AIs` computed at module-load time using `EMO_MAX_HOLD_DAYS` | day_trading_exit_engine.py:136-145 | **MEDIUM-HIGH** | YES (structural) |
| V4 | TOM bonus applied to ALL 4 AIs in a single loop with no per-AI switch | pipeline.py:1244-1275 | **MEDIUM** | YES (latent) |
| V5 | `SESSION_WEIGHTS` shared dict in settings.py (read-only config) | settings.py:63-76 | **LOW-MEDIUM** | Latent only |

---

## Detailed Findings

### V1 — HIGH RISK: simulate_emotional_exit TIME_CUT reads EMO_MAX_HOLD_DAYS (active bug)

**Location:** `src/engine/execution_simulator.py:629-643`

```python
# ─ 타임컷: 15:20 KST 이후 봉 — EMO_MAX_HOLD_DAYS<=1 일 때만 적용 ─
try:
    from src.config import settings as _settings_p50_tc
    _tc_max_hold = int(getattr(_settings_p50_tc, "EMO_MAX_HOLD_DAYS", 1))
except Exception:
    _tc_max_hold = 1
try:
    if _tc_max_hold <= 1 and hasattr(ts, "hour"):  # ← HunterAI도 이 조건을 통과해야 함
        if ts.hour > cutoff_h or (ts.hour == cutoff_h and ts.minute >= cutoff_m):
            return bar_close, (...)
```

**Called from:**
- `pipeline.py:2823` — HunterAI calls `simulate_emotional_exit()`
- `pipeline.py:2977` — EmotionalAI calls `simulate_emotional_exit()`

**Side effect:** When `EMO_MAX_HOLD_DAYS=3` (P50), the condition `_tc_max_hold <= 1` is False → TIME_CUT is SKIPPED for ALL callers including HunterAI. HunterAI is a 45-minute scalper — skipping TIME_CUT means it can hold positions for the entire day, violating its core strategy.

**Fix:** Create `simulate_hunter_exit()` in execution_simulator.py. HunterAI's TIME_CUT is ALWAYS active and must never check `EMO_*` settings.

---

### V2 — HIGH RISK: EMO_* exit overlays applied to HunterAI

**Location:** Inside `simulate_emotional_exit()` called by HunterAI (pipeline.py:2823)

Three EMO-only features fire for HunterAI:
1. `EMO_WILLIAMS_EXIT_ENABLED` (line 698) — Williams %R overbought exit
2. `EMO_PRE_EOD_LOCK_ENABLED` (line 651) — pre-EOD small profit lock at 14:50 KST
3. `EMO_BIG_WINNER_TIGHTEN_ENABLED` (line 762) — trail tightening at +7% high

**Impact:** HunterAI backtests are contaminated by EmotionalAI experimental flags. Setting `EMO_WILLIAMS_EXIT_ENABLED=False` to experiment with EmotionalAI also disables Williams exit for HunterAI.

**Fix:** Separate into `simulate_hunter_exit()` that reads only `HUNTER_*` settings.

---

### V3 — MEDIUM-HIGH: MANDATORY_CLOSE_AIs is a module-load-time constant coupling EMO setting

**Location:** `src/engine/day_trading_exit_engine.py:136-145`

```python
_emo_max_hold = int(getattr(_settings_p50, "EMO_MAX_HOLD_DAYS", 1))
if _emo_max_hold <= 1:
    MANDATORY_CLOSE_AIs: frozenset = frozenset({"EmotionalAI", "HunterAI"})
else:
    MANDATORY_CLOSE_AIs: frozenset = frozenset({"HunterAI"})  # P50: EmotionalAI 제외
```

**Issue:** This is evaluated ONCE at import time. If `EMO_MAX_HOLD_DAYS` changes between test runs without a full process restart, the cached value is stale. More critically, EmotionalAI's hold policy determines a constant that is shared across the pipeline's EOD forced close logic.

**Fix:** Replace with runtime function `get_mandatory_close_ais()` or per-AI exit policy table `EXIT_POLICY_BY_AI`.

---

### V4 — MEDIUM: TOM bonus applied to all 4 AIs in a single loop

**Location:** `src/engine/pipeline.py:1244-1275`

```python
# P24 (2026-05-19): Turn-of-Month (TOM) bonus — 4 AI 모두에 적용
for _ai_name_tom, _sigs_tom in signals_by_ai.items():
    for _s_tom in _sigs_tom:
        if getattr(_s_tom, "normalized_score", 0.0) > 0:
            _s_tom.normalized_score = min(100.0, float(_s_tom.normalized_score) + _tom_bonus)
```

**Issue:** The comment explicitly says "4 AI 모두" (all 4 AIs), but there is no per-AI switch. If a future experiment needs to test TOM bonus for one AI only, the current structure makes that impossible without code changes. Any modification affects all 4 AIs simultaneously.

**Fix:** Add `AI_FEATURE_FLAGS[ai_name].get("tom_bonus_enabled", True)` guard inside loop.

---

### V5 — LOW-MEDIUM: SESSION_WEIGHTS shared dict

**Location:** `src/config/settings.py:63-76`

```python
SESSION_WEIGHTS = {
    "MORNING": {"emotional": 0.45, "hunter": 0.35, "statistical": 0.20, "swing": 0.00},
    "AFTERNOON": {"statistical": 0.55, "swing": 0.45, "hunter": 0.00, "emotional": 0.00},
}
```

**Issue:** The `SESSION_WEIGHTS` dict is defined in settings but Codex confirmed no active reader in `src/` (only referenced in comments and `live_trading_engine.py` doc string). Current pipeline does not use SESSION_WEIGHTS for actual execution — it uses hardcoded AI-specific branches. However, the dict exists and could mislead future developers.

**Fix:** Mark as `# DEPRECATED — not used in main pipeline` or remove entirely.

---

## Codex Recommendation (gpt-5.5)

> "핵심 문제는 '함수 공유' 자체보다 **공유 함수 안에서 특정 AI 전용 설정을 직접 읽는 구조**입니다. `ai_name` guard는 긴급 패치로만 적합합니다. 근본 수정은 **AI별 exit function 또는 AI별 exit policy 주입**입니다."

---

## Recommended Refactoring Order

### Priority 1 — IMMEDIATE (blocking correctness)
**Split `simulate_emotional_exit()` → `simulate_hunter_exit()`**
- File: `src/engine/execution_simulator.py`
- Create new `simulate_hunter_exit()` that:
  - Reads only `HUNTER_*` settings (e.g., `HUNTER_MORNING_TP_PCT`)
  - NEVER reads `EMO_*` settings
  - Always applies TIME_CUT regardless of any hold day setting
  - Does NOT include Williams %R, PRE_EOD_LOCK, BIG_WINNER_TIGHTEN logic
- Update callers in `pipeline.py:2823` and `pipeline.py:2862` to use new function
- Estimated effort: ~2 hours (create 100-line function + update 2 call sites)

### Priority 2 — SHORT-TERM (structural correctness)
**Fix MANDATORY_CLOSE_AIs to be runtime-computed**
- File: `src/engine/day_trading_exit_engine.py`
- Replace module-level constant with `def get_mandatory_close_ais() -> frozenset`
- Or add AI-level `EXIT_POLICY_BY_AI = {"HunterAI": {"mandatory_eod_close": True}, ...}`
- Update all callers: `pipeline.py:3240,3247,3307`
- Estimated effort: ~1 hour

### Priority 3 — MEDIUM-TERM (isolation improvement)
**Capsule EmotionalAI exit policy as explicit object**
- Remove `from src.config import settings` reads inside `simulate_emotional_exit()`
- Accept `EmotionalExitPolicy` dataclass as parameter
- Caller at `pipeline.py:2977` constructs and passes the policy object
- Estimated effort: ~3 hours

### Priority 4 — LONG-TERM (per-AI feature flags)
**Add per-AI feature flags for cross-cutting concerns**
- TOM bonus: `AI_TOM_BONUS_ENABLED = {"EmotionalAI": True, "StatisticalAI": True, ...}`
- SESSION_WEIGHTS: deprecate or remove
- Estimated effort: ~2 hours

**Total estimated effort: ~8 hours for full independence refactoring**
