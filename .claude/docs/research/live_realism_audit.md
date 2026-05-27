# Live-Environment Realism Audit
**Date:** 2026-05-19
**Scope:** src/strategies/{emotional,swing,statistical,hunter}.py
**Auditor:** general-purpose subagent

---

## 1. Look-Ahead Bias / Forward-Looking Data Leaks

### [FINDING-1] HunterAI: Today's close/high/low read at signal time
**File:** `hunter.py:244-249`
**Code:**
```python
# 오늘 OHLC — close/high/low는 look-ahead이지만 turnover/display에만 사용
_hi    = float(data["high"].iloc[-1])
_lo    = float(data["low"].iloc[-1])
_cl    = float(prices.iloc[-1])
_op_now = float(data["open"].astype(float).iloc[-1])
```
**Assessment:** Comment acknowledges the look-ahead, claims these are used for "turnover/display only." However, `_cl` is used as a fallback for `_hi/_lo/_op_now` when exceptions occur (line 251-254), and `_op_now` is used for the critical VWAP gate check (`_vwap_ok = _op_now > _prev_vwap`, line 295). In backtest, if `data["open"].iloc[-1]` is the opening price of the decision bar (T-day open), this is NOT look-ahead. But if the DataFrame includes today's close at signal time (MORNING open), then `_cl = prices.iloc[-1]` is today's close — a genuine look-ahead. **Risk: Medium.** Depends on whether the data loader populates today's close at MORNING signal time.

### [FINDING-2] SwingAI: Weekly MA constructed using `datetime.date.today()` in backtest
**File:** `swing.py:1025`
**Code:**
```python
_dates = pd.bdate_range(end=datetime.date.today(), periods=len(_daily_close))
```
**Assessment:** When `data.index` lacks datetime type (common in backtest), the code reconstructs a date index using `today()` instead of `BACKTEST_DATE`. This anchors the weekly resample to today, not the backtest date. If backtest runs on historical data (e.g. 2023-10), the weekly boundary assignments will be wrong — bars assigned to wrong weeks. **Risk: Medium.** Affects `WEEKLY_DOWNTREND` gate and `_sw_branch_a_score` pathing.

### [FINDING-3] SwingAI BEAR_EXCEPTION: Always loads `date.today()` for flow data
**File:** `swing.py:1169`
**Code:**
```python
_flow_b = (_lif_b(_dt_b.date.today().isoformat()) or {}).get(ticker, {})
```
**Assessment:** This is a hardcoded `date.today()` — NOT using `BACKTEST_DATE`. In backtest, this always loads the live-date snapshot regardless of the simulation date being tested. This means a BEAR_EXCEPTION that should be evaluated on 2023-10-15 data will actually read today's (2026-05-19) investor flow. **Risk: HIGH. Genuine look-ahead/data contamination bug.**

### [FINDING-4] HunterAI Phase 2: `data["volume"].iloc[-1]` as EOD volume fallback
**File:** `hunter.py:222`
**Code:**
```python
_vol_now_sw = float(_vol_s.iloc[-1])
_avg_vol_20 = float(_vol_s.iloc[-21:-1].mean())
rvol_20 = _vol_now_sw / _avg_vol_20
```
**Assessment:** Used as EOD volume fallback when opening RVOL (`_rvol_op_sw`) is < 2.0. At MORNING signal time (09:xx), today's volume in the daily bar is zero or partial. If the data loader provides complete prior-day data only (correct), `iloc[-1]` is T-1 full day volume — no look-ahead. If data loader includes a live partial bar, this is partial-day volume being compared to 20d average. **Risk: Low-Medium.** Depends on data loader contract.

---

## 2. Default Neutral / Fallback Values

### [FINDING-5] SwingAI: Fallback fires real signals when market context is None
**File:** `swing.py:1100-1109`
**Code:**
```python
if self._market_ctx is None:
    base = float(max(30.0, ...))
    bd.reason = "Fallback mode — no macro context (align+MACD only)"
    return raw, bd
```
**Assessment:** When `_market_ctx` is None, SwingAI still returns a score (≥30), bypassing ALL macro gates: bear-market gate, VIX check, weekly downtrend filter, investor flow, SIDEWAYS branch gates. A score ≥30 can pass downstream score thresholds. **Risk: HIGH.** In live mode, if GlobalMarketContext injection fails (network error, exchange closed), SwingAI will generate unconstrained signals.

### [FINDING-6] RSI defaults to 50.0 across all strategies
**Files:**
- `swing.py:1352` `_rsi_ob = float(_ind_cache_sw.get("rsi14", 50.0))`
- `emotional.py:1243` `_rsi14_ov = float(_ind_ov.get("rsi14", 50.0))`
- `statistical.py:941` `_wk_rsi_ml = float(_ind_cache_s.get("weekly_rsi", 50.0))`
- `hunter.py:819` `"entry_stoch_k14": float(_ind_h.get("stoch_k14", 50.0))`

**Assessment:** RSI=50.0 default is "neutral" — it does not block signals. In emotional.py line 1243, `_rsi14_ov` feeds into gate checks; if RSI is truly missing (new listing, insufficient history), the 50.0 default will pass gates that require RSI < 70 or RSI > 30. **Risk: Low-Medium.** Strategy should return 0 (or skip) when indicator data is genuinely absent, not proceed with neutral assumption.

### [FINDING-7] VIX defaults to 20.0 across all strategies
**Files:**
- `swing.py:986` `_vix = float(getattr(self._market_ctx, "vix_proxy", 20.0))`
- `emotional.py:2332` `"entry_vix_proxy": float(getattr(... "vix_proxy", 20.0))`
- `hunter.py:491` `_vix_ht = float(getattr(self._market_ctx, "vix_proxy", 20.0))`
- `statistical.py:1010` `"entry_vix_proxy": float(getattr(... "vix_proxy", 20.0))`

**Assessment:** VIX=20.0 default is "moderate" — below the 22 VIX_CEIL and 25 stress thresholds. When VIX is genuinely missing/unavailable, all strategies will pass their VIX gates. If live VIX is actually 35+ (crisis), this masks the true risk environment. **Risk: Medium.** VIX gate in SwingAI (`vix_proxy >= 25.0` → block) would be bypassed during a real crisis if VIX data is unavailable.

### [FINDING-8] investor_flow `inst_net` default 0.0 allows signal when data missing
**Files:**
- `swing.py:1528` `_inst_t1 = float(_flow_t1[ticker].get("inst_net", 0.0))`
- `swing.py:2615` `_inst_net = float(_flow_sw.get("inst_net", 0.0))`
- `emotional.py:1755` `_inst_net_rct = float(_flow_rct.get("inst_net", 0.0))`

**Assessment:** `inst_net=0.0` means "no institutional activity" — the strategy proceeds as if institutions are neutral. This is arguably acceptable for bonus scoring. However in emotional.py:1771, `_inst_net_rct <= 0` is used as a VETO condition: if inst_net defaults to 0.0 when data is missing, the veto incorrectly fires (blocks the signal). **Risk: Low.** Fails safe (blocks) rather than fires; but creates false negatives.

### [FINDING-9] SwingAI `_mktcap` copy-paste bug in INSTITUTIONAL_PERSISTENT_BUY
**File:** `swing.py:1529`
**Code:**
```python
_inst_t1 = float(_flow_t1[ticker].get("inst_net", 0.0))
_mktcap  = float(_flow_t1[ticker].get("inst_net", 0.0))  # 시총 프록시 없음
```
**Assessment:** `_mktcap` is assigned from `inst_net` field, not `market_cap`. Comment acknowledges "no market cap proxy." `_mktcap` is never used in this block, so this is a dead variable — not an active bug. But it indicates incomplete implementation.

---

## 3. Macro Data Availability at MORNING Signal Time

### [FINDING-10] investor_flow is a D+1 publication — used at MORNING of D
**Files:**
- `emotional.py:268` loads `load_investor_flow(date_str)` where `date_str = BACKTEST_DATE`
- `swing.py:1526` loads `load_investor_flow(_ds_inst)` where `_ds_inst = BACKTEST_DATE`
- `hunter.py:713` calls `get_institutional_score(_date_str_h2, ticker)` where date = `BACKTEST_DATE`

**Assessment:** Korean institutional/foreign investor flow (KRX 투자자별 매매동향) for trade-date D is published **after market close on D**, accessible ~D+1 morning. If a strategy for MORNING of D loads `investor_flow(D)`, it reads D-day's flow. For backtest this works because historical data exists. In **live trading at 09:xx on D**, KRX flow for D is not yet published. The strategies must be loading **D-1 flow** at MORNING entry.

**Key question:** Does `load_investor_flow(BACKTEST_DATE)` load D-day's flow (leak) or D-1's flow (correct)? This depends on how `snapshot_store` manages this. If snapshots are captured EOD and `BACKTEST_DATE` snapshot contains the prior session's flow data, it's correct. If it contains D-day intraday flow, it's a leak.

**Risk: CRITICAL to verify.** The snapshot naming convention is the gating question. Without inspecting `snapshot_store`, this is unresolvable by static analysis alone.

### [FINDING-11] VIX, USDKRW in GlobalMarketContext are pre-market data (acceptable)
**Files:** Used via `getattr(self._market_ctx, "vix_level", None)` etc.

**Assessment:** VIX and USDKRW are available pre-market (09:00 KST) via previous US session close. This is appropriate for MORNING signal generation. No issue.

### [FINDING-12] `entry_weekday` always uses `date.today()` in ML feature recording
**Files:**
- `statistical.py:1013` `"entry_weekday": float(_dt.date.today().weekday())`
- `emotional.py:2344` `"entry_weekday": float(_dt_e.date.today().weekday())`
- `swing.py:1992` `"entry_weekday": float(_dt.date.today().weekday())`
- `hunter.py:824` `"entry_weekday": float(_dt_h.date.today().weekday())`

**Assessment:** In backtest, `date.today()` is always the current system date (2026-05-19), not the backtest simulation date. When ML features for 2023-10-15 backtest are recorded, `entry_weekday` will be the weekday of 2026-05-19 — completely wrong. This contaminates the training dataset for ML meta-labeling. **Risk: MEDIUM-HIGH for ML training data integrity.** The strategy still fires correctly (weekday is only in ML feature vector), but the ML model trained on this data will have corrupted weekday features.

---

## Summary Table

| # | File | Line | Type | Severity |
|---|------|------|------|---------|
| F-1 | hunter.py | 244-249 | Look-ahead (guarded) | Low-Med |
| F-2 | swing.py | 1025 | Wrong date anchor in backtest | Medium |
| F-3 | swing.py | 1169 | `date.today()` instead of BACKTEST_DATE for flow | **HIGH** |
| F-4 | hunter.py | 222-224 | Partial-day volume (loader-dependent) | Low-Med |
| F-5 | swing.py | 1100-1109 | Macro-None fallback fires signals | **HIGH** |
| F-6 | multiple | various | RSI default 50.0 passes gates | Low-Med |
| F-7 | multiple | various | VIX default 20.0 masks crisis | Medium |
| F-8 | multiple | various | inst_net 0.0 creates false vetoes | Low |
| F-9 | swing.py | 1529 | _mktcap copy-paste from inst_net | Low (dead var) |
| F-10 | multiple | various | D+1 investor_flow at MORNING | **CRITICAL (verify)** |
| F-11 | multiple | various | VIX/USDKRW from pre-market | OK |
| F-12 | multiple | various | entry_weekday always today() in backtest | Med-High (ML) |

---

## Top 5 Fixes (Prioritized)

### Fix 1 — CRITICAL: Verify investor_flow snapshot date semantics
**Files:** `src/data/snapshot_store.py` + all strategies
Confirm that `load_investor_flow(date_str)` for `date_str=D` returns D-1 data (prior session's published flow), not D's intraday/future data. If it returns D-day flow, all strategies that call it at MORNING must shift to `load_investor_flow(prev_business_day(D))`.

### Fix 2 — HIGH: SwingAI BEAR_EXCEPTION hardcoded `date.today()` 
**File:** `swing.py:1169`
Replace `_dt_b.date.today().isoformat()` with `_BD_b.isoformat() if _BD_b is not None else _dt_b.date.today().isoformat()` (same pattern used elsewhere in the file). Add `from src.config.settings import BACKTEST_DATE as _BD_b` before the block.

### Fix 3 — HIGH: SwingAI None-context fallback should block, not fire
**File:** `swing.py:1100-1109`
The `_market_ctx is None` path currently returns a valid signal bypassing all risk gates. Should either (a) return `0.0` with reason `"NO_MARKET_CONTEXT"`, or (b) only proceed if a whitelist of critical macro fields can be supplied via an alternative path. Change `max(30.0, ...)` to return `0.0, bd` with appropriate reason string.

### Fix 4 — MEDIUM-HIGH: Fix `entry_weekday` to use BACKTEST_DATE in backtest
**Files:** `emotional.py:2344`, `statistical.py:1013`, `swing.py:1992`, `hunter.py:824`
Pattern: `float(_BD.weekday() if _BD is not None else _dt.date.today().weekday())` — use the already-imported `BACKTEST_DATE` object rather than `date.today()`. This fixes ML training data corruption across all 4 strategies.

### Fix 5 — MEDIUM: SwingAI weekly resample date anchor
**File:** `swing.py:1025`
Replace `end=datetime.date.today()` with:
```python
_anchor = getattr(settings, "BACKTEST_DATE", None) or datetime.date.today()
_dates  = pd.bdate_range(end=_anchor, periods=len(_daily_close))
```
This ensures backtest weekly resampling uses the simulation date, not the system date.

---

*Audit completed 2026-05-19. Full search covered ~4,000+ lines across 4 strategy files.*
