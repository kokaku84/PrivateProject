"""ML Signal Filter — Level-2 메타 레이블링 필터.

파이프라인 Step 3 (신호 랭킹) 이후, Step 4 (포지션 사이징) 이전에 적용.
ML 앙상블 모델의 P(win) >= threshold인 신호만 통과시킨다.

모델 경로: data/ml/model_xgb.pkl, model_lgbm.pkl, model_lr.pkl
임계값: ML_SIGNAL_THRESHOLD (기본 0.65)

OOS 성능 (2026-03-10~04-22):
  AUC=0.6582, WR 54.7%→61.8%, 수익률 +72.9%→+88.5%
  P≥0.65~0.70: WR 59.1%, P≥0.70: WR 68.1%
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

import numpy as np

from src.utils.logger import logger

if TYPE_CHECKING:
    from src.core.global_context import GlobalMarketContext

# ── 모델 경로 & 설정 ─────────────────────────────────────────────────────────
_ML_DIR   = Path("data/ml")
ML_SIGNAL_THRESHOLD = 0.65   # OOS WR 59~68% 구간 (0.60~0.65 WR 44%로 불안정)

FEATURE_COLS = [
    "entry_rsi14", "entry_cci14", "entry_atr_pct", "entry_bb_pct",
    "entry_macd_hist", "entry_ma20_dist", "entry_align_s", "entry_macd_s",
    "entry_vol_ratio", "entry_weekly_tf", "entry_monthly_tf",
    "entry_global_idx", "entry_sector_s", "entry_vix_proxy",
    "entry_foreign_ratio", "entry_inst_ratio", "entry_weekly_rsi",
    "entry_sector_rel_5d", "entry_rule_score", "entry_rsi_slope5",
    "entry_vol_trend", "entry_ks_rel_str5", "entry_consec_down",
    "entry_roe", "entry_roa", "entry_operating_margin", "entry_net_profit_margin",
    "entry_per", "entry_pbr", "entry_debt_equity", "entry_revenue_growth_yoy",
    "eps_yield", "quality_score", "debt_stress_flag",
    # Phase 5-A: Macro environmental features (2026-05-15)
    "entry_vix_level",
    "entry_vix_delta_1d",
    "entry_usdkrw_level",
    "entry_usdkrw_delta_1d",
    "entry_us10y_level",
    "entry_us10y_delta_bp",
    "entry_nvda_overnight_ret",
    "entry_usdjpy_delta_1d_pct",
    "entry_market_retail_intensity",
    "entry_market_foreign_intensity",
    "entry_fomc_impact_day",
    # Phase 6: ML-learnable flow z-score features (Codex 2026-05-15)
    "entry_retail_flow_z20",
    "entry_foreign_flow_z20",
    "entry_gap_reversal_z60",
    "entry_retail_chase_pressure",
]

SENTINEL_MAP = {
    "entry_per": -1.0, "entry_pbr": -1.0, "entry_debt_equity": -1.0,
    "entry_inst_ratio": -1.0, "entry_foreign_ratio": -1.0,
    "entry_roe": -999.0, "entry_roa": -999.0,
    "entry_operating_margin": -999.0, "entry_net_profit_margin": -999.0,
    "entry_revenue_growth_yoy": -999.0,
}


class MLSignalFilter:
    """ML 앙상블 기반 신호 필터 (meta-labeling Level-2)."""

    def __init__(self, threshold: float = ML_SIGNAL_THRESHOLD):
        self.threshold = threshold
        self._models: dict = {}
        self._feature_medians: dict = {}  # NaN 대체용 median (학습 데이터 기반)
        self._enabled = False
        self._load_models()

    def _load_models(self) -> None:
        try:
            import joblib
        except ImportError:
            logger.warning("[MLFilter] joblib 미설치 — ML 필터 비활성화")
            return

        loaded = []
        try:
            self._models["xgb"] = joblib.load(_ML_DIR / "model_xgb.pkl")
            loaded.append("xgb")
        except Exception as e:
            logger.debug(f"[MLFilter] XGBoost 로드 실패: {e}")

        try:
            self._models["lgbm"] = joblib.load(_ML_DIR / "model_lgbm.pkl")
            loaded.append("lgbm")
        except Exception as e:
            logger.debug(f"[MLFilter] LightGBM 로드 실패: {e}")

        try:
            pkg = joblib.load(_ML_DIR / "model_lr.pkl")
            self._models["lr"] = pkg["model"]
            self._models["lr_scaler"] = pkg["scaler"]
            loaded.append("lr")
        except Exception as e:
            logger.debug(f"[MLFilter] LogisticRegression 로드 실패: {e}")

        try:
            meta = joblib.load(_ML_DIR / "model_meta.pkl")
            # meta에 median이 있으면 사용, 없으면 0으로 대체
            self._feature_medians = meta.get("feature_medians", {})
        except Exception:
            pass

        if loaded:
            self._enabled = True
            logger.info(f"[MLFilter] 로드 완료 ({loaded}), 임계값={self.threshold}")
        else:
            logger.warning("[MLFilter] 모델 없음 — ML 필터 비활성화")

    @property
    def enabled(self) -> bool:
        return self._enabled

    def score_ticker(
        self,
        ticker: str,
        ctx: "GlobalMarketContext",
        ind: dict,
        bd: object,
        flow: dict,
        market_5d_avg: float = 0.0,
        flow_history: Optional[dict] = None,
    ) -> float:
        """단일 종목의 ML P(win) 반환. 모델 없거나 오류 시 0.5 반환."""
        if not self._enabled:
            return 0.5

        try:
            fv = self._extract_features(
                ticker, ctx, ind, bd, flow, market_5d_avg, flow_history or {},
            )
            return float(self._predict(fv))
        except Exception as e:
            logger.debug(f"[MLFilter] {ticker} 스코어 계산 실패: {e}")
            return 0.5

    def filter_ranked(
        self,
        ai_name: str,
        ranked: List[Tuple[str, float, object]],
        ctx: "GlobalMarketContext",
        indicator_cache: dict,
        bdmap: dict,
        investor_flow: dict,
        market_5d_avg: float = 0.0,
        entry_date_str: Optional[str] = None,
    ) -> List[Tuple[str, float, object]]:
        """ranked 리스트에서 ML 필터 통과 신호만 반환.

        Args:
            ranked: [(ticker, score, signal), ...] (내림차순 정렬됨)
            bdmap: {(ai_name, ticker): ScoreBreakdown}
            entry_date_str: ISO date for z-score history load. If None, defaults
                to BACKTEST_DATE or today.

        Returns:
            ML 필터 통과 신호 리스트 (순서 유지, ml_prob 속성 주입)
        """
        if not self._enabled:
            return ranked

        # Phase 6: load z-score flow history once per filter_ranked call
        # (avoid per-ticker repeat I/O). Used by _extract_features.
        flow_history: dict = {}
        try:
            if entry_date_str is None:
                import datetime as _dt_fr
                from src.config import settings as _cfg_fr
                _bd = getattr(_cfg_fr, "BACKTEST_DATE", None)
                entry_date_str = (
                    _bd.isoformat() if _bd else _dt_fr.date.today().isoformat()
                )
            from src.ml.zscore_helpers import load_flow_history
            flow_history = load_flow_history(entry_date_str)
        except Exception as _hist_err:
            logger.debug(f"[MLFilter] flow_history 로드 실패: {_hist_err}")

        passed, filtered = [], []
        for ticker, score, sig in ranked:
            ind  = indicator_cache.get(ticker, {})
            bd   = bdmap.get((ai_name, ticker))
            flow = investor_flow.get(ticker, {})
            prob = self.score_ticker(
                ticker, ctx, ind, bd, flow, market_5d_avg, flow_history,
            )

            # Signal 객체에 ml_prob 속성 주입 (narrative용)
            try:
                object.__setattr__(sig, "ml_prob", prob)
            except (TypeError, AttributeError):
                pass

            if prob >= self.threshold:
                passed.append((ticker, score, sig))
            else:
                filtered.append(ticker)

        if filtered:
            logger.info(
                f"[MLFilter] {ai_name}: {len(passed)}/{len(ranked)} 통과 "
                f"(필터링: {filtered[:5]}{'...' if len(filtered)>5 else ''})"
            )
        return passed

    # ── 피처 추출 ─────────────────────────────────────────────────────────────
    def _extract_features(
        self,
        ticker: str,
        ctx: "GlobalMarketContext",
        ind: dict,
        bd: object,
        flow: dict,
        market_5d_avg: float = 0.0,
        flow_history: Optional[dict] = None,
    ) -> dict:
        from src.utils.indicators import rsi as _calc_rsi

        fund = ctx.fundamental_data.get(ticker, {}) if hasattr(ctx, "fundamental_data") else {}
        daily_df = ctx.market_data.get(ticker)

        # ── 주봉 RSI ──────────────────────────────────────────────────
        weekly_rsi = -1.0
        wdf = ctx.weekly_data.get(ticker) if hasattr(ctx, "weekly_data") else None
        if wdf is not None and len(wdf) >= 15:
            try:
                weekly_rsi = float(_calc_rsi(wdf["close"], 14))
            except Exception:
                pass

        # ── 섹터 상대 수익률 5일 ─────────────────────────────────────
        sector_rel_5d = 0.0
        if daily_df is not None and len(daily_df) >= 6:
            try:
                t5d = (daily_df["close"].iloc[-1] / daily_df["close"].iloc[-6] - 1.0) * 100.0
                sk  = ctx.get_sector_for(ticker)
                s5d = (ctx.kr_sector_multipliers.get(sk, 1.0) - 1.0) * 100.0
                sector_rel_5d = float(t5d - s5d)
            except Exception:
                pass

        # ── RSI 기울기 5일 ────────────────────────────────────────────
        rsi_slope5 = 0.0
        if daily_df is not None and len(daily_df) >= 20:
            try:
                rsi_slope5 = (
                    float(_calc_rsi(daily_df["close"], 14))
                    - float(_calc_rsi(daily_df["close"].iloc[:-5], 14))
                ) / 5.0
            except Exception:
                pass

        # ── 거래량 추세 ───────────────────────────────────────────────
        vol_trend = 1.0
        if daily_df is not None and "volume" in daily_df.columns and len(daily_df) >= 20:
            try:
                v5  = float(daily_df["volume"].iloc[-5:].mean())
                v20 = float(daily_df["volume"].iloc[-20:].mean())
                vol_trend = v5 / v20 if v20 > 0 else 1.0
            except Exception:
                pass

        # ── KS 상대 강도 5일 ─────────────────────────────────────────
        ks_rel_str5 = 0.0
        if daily_df is not None and len(daily_df) >= 6:
            try:
                ks_rel_str5 = float(
                    (daily_df["close"].iloc[-1] / daily_df["close"].iloc[-6] - 1.0) * 100.0
                    - market_5d_avg
                )
            except Exception:
                pass

        # ── 연속 하락일 수 ────────────────────────────────────────────
        consec_down = 0
        if daily_df is not None and len(daily_df) >= 2:
            try:
                closes = daily_df["close"].values
                for j in range(len(closes) - 1, 0, -1):
                    if closes[j] < closes[j - 1]:
                        consec_down += 1
                    else:
                        break
                consec_down = min(consec_down, 10)
            except Exception:
                pass

        # ── ScoreBreakdown 파생값 ─────────────────────────────────────
        if bd is not None:
            align_s    = min(max(float(getattr(bd, "price_momentum_contrib",  0.0)) / 40.0, 0.0), 1.0)
            macd_s     = min(max(float(getattr(bd, "sector_momentum_contrib", 0.0)) / 25.0, 0.0), 1.0)
            weekly_tf  = float(getattr(bd, "multi_tf_alignment", 0.5))
            monthly_tf = float(getattr(bd, "monthly_tf", 0.5))
            rule_score = float(
                getattr(bd, "price_momentum_contrib",   0.0)
                + getattr(bd, "sector_momentum_contrib",  0.0)
                + getattr(bd, "global_sentiment_contrib", 0.0)
                + getattr(bd, "volume_expansion_contrib", 0.0)
            )
            bd_rsi14 = float(getattr(bd, "rsi14", -1.0))
            bd_cci14 = float(getattr(bd, "cci14",  0.0))
        else:
            align_s = macd_s = 0.5
            weekly_tf = monthly_tf = 0.5
            rule_score = 0.0
            bd_rsi14 = -1.0
            bd_cci14 = 0.0

        # ── VIX ───────────────────────────────────────────────────────
        vix = float(ctx.vix_proxy)

        # ── DART 기본 재무 ───────────────────────────────────────────
        roe             = float(fund.get("roe",              -999.0) or -999.0)
        roa             = float(fund.get("roa",              -999.0) or -999.0)
        op_margin       = float(fund.get("operating_margin", -999.0) or -999.0)
        net_margin      = float(fund.get("net_profit_margin",-999.0) or -999.0)
        rev_growth      = float(fund.get("revenue_growth_yoy",-999.0)or -999.0)
        per_val         = float(fund.get("per",              -1.0)   or -1.0)
        pbr_val         = float(fund.get("pbr",              -1.0)   or -1.0)
        de_val          = float(fund.get("debt_equity",      -1.0)   or -1.0)

        # ── 파생 피처 ──────────────────────────────────────────────
        eps_yield        = (1.0 / per_val) if per_val > 0 else np.nan
        quality_score    = (
            int(roa > 0)
            + int(op_margin > 5.0)
            + int(de_val not in (-1.0, -999.0) and de_val < 150.0)
            + int(roe > 8.0)
            + int(per_val > 0)
        )
        debt_stress_flag = int(
            (de_val not in (-1.0, -999.0) and de_val > 250.0)
            or (roa not in (-999.0,) and roa < -10.0)
        )

        # ── Phase 6 z-score features (helpers in src/ml/zscore_helpers.py) ───
        # Per Codex Phase 6 Step 5 review: pure compute, no I/O.
        # flow_history is loaded once per filter_ranked() call and passed in.
        entry_retail_flow_z20 = 0.0
        entry_foreign_flow_z20 = 0.0
        entry_gap_reversal_z60 = 0.0
        entry_retail_chase_pressure = 0.0
        try:
            from src.ml.zscore_helpers import (
                compute_retail_foreign_z, compute_gap_reversal_z,
                compute_retail_chase_pressure,
            )
            _today_retail = float(flow.get("retail_net", 0.0)) if flow else 0.0
            _today_foreign = float(flow.get("foreign_net", 0.0)) if flow else 0.0
            _hist = (flow_history or {}).get(ticker, [])
            entry_retail_flow_z20, entry_foreign_flow_z20 = compute_retail_foreign_z(
                _today_retail, _today_foreign, _hist,
            )
            entry_gap_reversal_z60 = compute_gap_reversal_z(daily_df)
            # Today's change_pct and 5d return from daily_df (look-ahead-free)
            _chg_pct = 0.0
            _ret5d = 0.0
            if daily_df is not None and "close" in daily_df.columns and len(daily_df) >= 2:
                try:
                    _c = daily_df["close"].values
                    _chg_pct = float((_c[-1] / _c[-2] - 1.0) * 100.0) if _c[-2] != 0 else 0.0
                    if len(_c) >= 6 and _c[-6] != 0:
                        _ret5d = float((_c[-1] / _c[-6] - 1.0) * 100.0)
                except Exception:
                    pass
            entry_retail_chase_pressure = compute_retail_chase_pressure(
                entry_retail_flow_z20, _chg_pct, _ret5d,
            )
        except Exception as _z_err:
            logger.debug(f"[MLFilter] {ticker} z-score 계산 실패: {_z_err}")

        return {
            "entry_rsi14":              float(ind.get("rsi14",         bd_rsi14)),
            "entry_cci14":              float(ind.get("cci14",         bd_cci14)),
            "entry_atr_pct":            float(ind.get("atr_pct",       0.0)),
            "entry_bb_pct":             float(ind.get("bb_pct",        0.5)),
            "entry_macd_hist":          float(ind.get("macd_hist",     0.0)),
            "entry_ma20_dist":          float(ind.get("ma20_dist_pct", 0.0)),
            "entry_align_s":            align_s,
            "entry_macd_s":             macd_s,
            "entry_vol_ratio":          float(ind.get("vol_ratio", 1.0)),
            "entry_weekly_tf":          weekly_tf,
            "entry_monthly_tf":         monthly_tf,
            "entry_global_idx":         float(ctx.global_index),
            "entry_sector_s":           float(
                ctx.micro_sector_scores.get(ctx.get_sector_for(ticker), -1.0)
                if hasattr(ctx, "micro_sector_scores") else -1.0
            ),
            "entry_vix_proxy":          vix,
            "entry_foreign_ratio":      float(flow.get("foreign_ratio", -1.0)),
            "entry_inst_ratio":         float(flow.get("inst_ratio",    -1.0)),
            "entry_weekly_rsi":         weekly_rsi,
            "entry_sector_rel_5d":      sector_rel_5d,
            "entry_rule_score":         rule_score,
            "entry_rsi_slope5":         rsi_slope5,
            "entry_vol_trend":          vol_trend,
            "entry_ks_rel_str5":        ks_rel_str5,
            "entry_consec_down":        float(consec_down),
            "entry_roe":                roe,
            "entry_roa":                roa,
            "entry_operating_margin":   op_margin,
            "entry_net_profit_margin":  net_margin,
            "entry_per":                per_val,
            "entry_pbr":                pbr_val,
            "entry_debt_equity":        de_val,
            "entry_revenue_growth_yoy": rev_growth,
            "eps_yield":                float(eps_yield) if not np.isnan(eps_yield) else np.nan,
            "quality_score":            float(quality_score),
            "debt_stress_flag":         float(debt_stress_flag),
            # Phase 6 z-score features (live inference parity with pipeline)
            "entry_retail_flow_z20":         entry_retail_flow_z20,
            "entry_foreign_flow_z20":        entry_foreign_flow_z20,
            "entry_gap_reversal_z60":        entry_gap_reversal_z60,
            "entry_retail_chase_pressure":   entry_retail_chase_pressure,
        }

    def _predict(self, fv: dict) -> float:
        """피처 딕셔너리 → 앙상블 P(win).

        XGBoost/LightGBM: NaN 네이티브 지원 → raw 배열 사용
        LogisticRegression: NaN 불가 → median 대체
        """
        import numpy as np

        # sentinel → NaN
        for col, sentinel in SENTINEL_MAP.items():
            if col in fv and fv[col] == sentinel:
                fv[col] = np.nan

        medians = self._feature_medians

        # raw 배열 (XGB/LGBM용 — NaN 포함)
        row_raw = np.array([
            fv.get(c, np.nan) for c in FEATURE_COLS
        ], dtype=float)

        # imputed 배열 (LR용 — NaN → median)
        row_imp = np.where(
            np.isnan(row_raw),
            np.array([medians.get(c, 0.0) for c in FEATURE_COLS], dtype=float),
            row_raw,
        )

        import pandas as _pd
        import warnings as _w
        preds = []
        df_raw = _pd.DataFrame([dict(zip(FEATURE_COLS, row_raw))])
        df_imp = _pd.DataFrame([dict(zip(FEATURE_COLS, row_imp))])

        if "xgb" in self._models:
            try:
                preds.append(self._models["xgb"].predict_proba(df_raw)[0, 1])
            except Exception:
                pass

        if "lgbm" in self._models:
            try:
                with _w.catch_warnings():
                    _w.simplefilter("ignore")
                    preds.append(self._models["lgbm"].predict_proba(df_raw)[0, 1])
            except Exception:
                pass

        if "lr" in self._models and "lr_scaler" in self._models:
            try:
                with _w.catch_warnings():
                    _w.simplefilter("ignore")
                    row_s = self._models["lr_scaler"].transform(df_imp)
                preds.append(self._models["lr"].predict_proba(row_s)[0, 1])
            except Exception:
                pass

        return float(np.mean(preds)) if preds else 0.5


# ── 싱글톤 인스턴스 (pipeline에서 공유) ─────────────────────────────────────
_ml_filter: Optional[MLSignalFilter] = None


def get_ml_filter() -> MLSignalFilter:
    global _ml_filter
    if _ml_filter is None:
        _ml_filter = MLSignalFilter()
    return _ml_filter
