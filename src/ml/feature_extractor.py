"""
Phase 2-A: ML 피처 추출기
trade_pairs DB → 학습용 피처 행렬 + 레이블 변환.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)

# ── AI별 rr_hit 임계값 ──────────────────────────────────────────────────────
_RR_HIT_THRESHOLDS: dict[str, float] = {
    "StatisticalAI": 2.0,   # 3.0→2.0: 평균회귀 소폭 반등 현실화
    "SwingAI":        3.5,   # 3.0→3.5: 5-10일 추세 더 큰 움직임 반영
    "HunterAI":       1.5,
    "EmotionalAI":    3.0,
}

# ── 채움률 임계값 ──────────────────────────────────────────────────────────
_FILL_RATE_THRESHOLD = 0.70

# ── 컬럼별 임계값 오버라이드 (기본값: _FILL_RATE_THRESHOLD) ────────────────
_FILL_RATE_OVERRIDES: dict[str, float] = {
    # 음수 EPS 기업(적자) 제외 후 ~68% — 손실기업 PER은 무의미하므로 정상 동작
    "entry_per": 0.60,
    # 전년도 동일 분기 캐시 필요 → 2022년 이전 거래는 비교 불가 (~50% 예상)
    "entry_eps_turnaround": 0.50,
    # 분기 교차캐시 매출 — quarterly cache 재수집 후 fill rate 개선 예상 (~70%)
    # 재수집 전에는 revenue 필드 없으므로 낮은 임계값 허용
    "entry_revenue_growth_qtr": 0.40,
    # CFO 현금흐름률 — CF 항목 reporting 기업 한정 (~60%)
    "entry_cfo_margin": 0.40,
}

# ── 항상 포함할 핵심 피처 (100% fill 확인됨) ─────────────────────────────
_CORE_FEATURES = [
    # 기술 지표
    "entry_rsi14", "entry_cci14", "entry_atr_pct", "entry_bb_pct",
    "entry_macd_hist", "entry_ma20_dist",
    # 전략 시그널
    "entry_align_s", "entry_macd_s", "entry_vol_ratio",
    "entry_weekly_tf", "entry_monthly_tf",
    # 시장 컨텍스트
    "entry_global_idx", "entry_sector_s",
    "entry_vix_proxy", "entry_vix_regime",
    # 섹터 상대 수익
    "entry_sector_rel_5d",
    # 규칙 점수 — entry_rule_score 제거: Spearman=-0.057 (노이즈, 예측력 없음)
    # P5 추가 피처
    "entry_rsi_slope5",
    "entry_vol_trend",
    "entry_ks_rel_str5",
    # SwingAI 반등 타이밍 피처
    "entry_consec_down",
    # Loop D 추가 피처 (2026-05-11)
    "entry_stoch_k14",
    "entry_60d_low_dist_pct",
    # Loop H 추가 피처 (2026-05-11) — DB 기존 컬럼, ML 미사용이었음
    "entry_60d_high_dist_pct",
    "entry_candle_body_pct",
    "entry_5d_return_pct",
]

# ── 조건부 피처 (채움률 검증 후 포함 여부 결정) ───────────────────────────
_CONDITIONAL_FEATURES = [
    "entry_per", "entry_pbr", "entry_roe",
    "entry_foreign_ratio", "entry_inst_ratio",
    "entry_weekly_rsi",
    # DART 연간 재무비율 (backfill 후 ~84% fill 예상)
    "entry_debt_equity",
    "entry_dividend_yield",
    "entry_net_profit_margin",
    "entry_revenue_growth_yoy",
    "entry_roa",
    "entry_operating_margin",
    # DART P3 파생 피처
    "entry_eps_turnaround",       # 흑자전환 플래그 (-1=미수집, 0=해당없음, 1=흑자전환)
    "entry_revenue_growth_qtr",   # 분기 교차캐시 매출증가율 (quarterly YoY %)
    "entry_cfo_margin",           # 영업현금흐름률 (CFO/매출×100, 현금창출력)
    # Phase 6: ML-learnable flow z-score features (Codex 2026-05-15, clipped [-5,+5])
    "entry_retail_flow_z20",
    "entry_foreign_flow_z20",
    "entry_gap_reversal_z60",
    "entry_retail_chase_pressure",
]

# ── 컬럼별 미수집 sentinel 값 (fill rate 검증 + imputation에 사용) ─────────
_MISSING_SENTINELS: dict[str, float] = {
    "entry_per":                 -1.0,
    "entry_pbr":                 -1.0,
    "entry_roe":                 -999.0,   # DB DEFAULT -999.0
    "entry_foreign_ratio":       -1.0,
    "entry_inst_ratio":          -1.0,
    "entry_weekly_rsi":          -1.0,
    "entry_debt_equity":         -1.0,     # DB DEFAULT -1.0
    "entry_dividend_yield":      0.0,      # DB DEFAULT 0.0 (무배당과 미수집 혼재)
    "entry_net_profit_margin":   -999.0,   # DB DEFAULT -999.0
    "entry_revenue_growth_yoy":  -999.0,   # DB DEFAULT -999.0
    "entry_roa":                 -999.0,   # DB DEFAULT -999.0
    "entry_operating_margin":    -999.0,   # DB DEFAULT -999.0
    "entry_eps_turnaround":      -1.0,     # DB DEFAULT -1.0 (-1=미수집, 0=해당없음, 1=흑자전환)
    "entry_revenue_growth_qtr":  -999.0,  # DB DEFAULT -999.0
    "entry_cfo_margin":          -999.0,  # DB DEFAULT -999.0
}

# ── 파생 피처 (extract() 내에서 계산) ────────────────────────────────────
# entry_weekday, rsi_cci_cross: 기술적 파생
# eps_yield:       EPS/진입가 — PER 역수, 음수EPS시 0 (ML 안정성 높음)
# quality_score:   Piotroski-lite 0~5점 복합 품질 지표
# debt_stress_flag: 재무 불안정 경고 (D/E>250% OR ROA<-10%)
_DERIVED_FEATURES = [
    "entry_weekday", "rsi_cci_cross",
    "eps_yield", "quality_score", "debt_stress_flag",
]


@dataclass
class ExtractResult:
    df: pd.DataFrame                      # 피처 + 레이블 DataFrame
    feature_cols: list[str]               # 모델에 사용할 피처 컬럼 목록
    removed_features: list[str]           # 채움률 부족으로 제거된 피처
    fill_rates: dict[str, float]          # 조건부 피처별 채움률
    label_cols: list[str] = field(default_factory=lambda: ["pnl_pct", "win", "rr_hit"])


class FeatureExtractor:
    """
    trade_pairs 테이블 → ML 학습용 피처 행렬 변환.

    사용 예:
        extractor = FeatureExtractor("data/portfolio_persist.db")
        result = extractor.extract("StatisticalAI", "2025-04-09", "2026-04-08")
        X = result.df[result.feature_cols]
        y = result.df["win"]
    """

    def __init__(self, db_path: str = "data/portfolio_persist.db") -> None:
        self._db_path = db_path

    # ──────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────

    def extract(
        self,
        ai_name: str,
        start_date: str,
        end_date: str,
        min_samples: int = 30,
    ) -> ExtractResult:
        """
        trade_pairs 테이블에서 완결된 거래 로드 → 피처 + 레이블 DataFrame 반환.

        Args:
            ai_name:     "StatisticalAI" | "SwingAI" | "HunterAI" | "EmotionalAI"
            start_date:  ISO 날짜 ("2025-04-09")
            end_date:    ISO 날짜 ("2026-04-08")
            min_samples: 이 미만이면 ValueError (모델 훈련 불가)

        Returns:
            ExtractResult — df, feature_cols, removed_features, fill_rates
        """
        df = self._load_from_db(ai_name, start_date, end_date)

        if len(df) < min_samples:
            raise ValueError(
                f"[FeatureExtractor] {ai_name}: {len(df)}건 < 최소 {min_samples}건 — 모델 훈련 불가"
            )

        logger.info(f"[FeatureExtractor] {ai_name}: {len(df)}건 로드 ({start_date}~{end_date})")

        # 1) 채움률 검증 → 제거 목록
        removed, fill_rates = self._validate_fill_rates(df)

        # 2) 파생 피처 추가
        df = self._add_derived_features(df, ai_name)

        # 3) 레이블 생성
        df = self._add_labels(df, ai_name)

        # 4) 최종 피처 컬럼 목록
        feature_cols = _CORE_FEATURES.copy()
        for col in _CONDITIONAL_FEATURES:
            if col not in removed:
                feature_cols.append(col)
        feature_cols.extend(_DERIVED_FEATURES)

        # StatAI 역전 피처 동적 추가
        _STAT_INV_FEATURES = [
            "entry_rsi_inv", "entry_bb_oversold",
            "entry_consec_down_pos", "stat_oversold_score",
        ]
        if ai_name == "StatisticalAI":
            feature_cols.extend(f for f in _STAT_INV_FEATURES if f not in feature_cols)

        # 5) NaN 대체 (entry_rsi14 -1 → 50 등 sentinel 처리)
        df = self._impute_sentinels(df, feature_cols)

        # 유효 컬럼만 유지 (DB에 없을 수 있는 컬럼 방어)
        feature_cols = [c for c in feature_cols if c in df.columns]

        logger.info(
            f"[FeatureExtractor] {ai_name}: 피처 {len(feature_cols)}개, "
            f"제거 {len(removed)}개 ({removed})"
        )

        return ExtractResult(
            df=df,
            feature_cols=feature_cols,
            removed_features=removed,
            fill_rates=fill_rates,
        )

    # ──────────────────────────────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────────────────────────────

    def _load_from_db(self, ai_name: str, start_date: str, end_date: str) -> pd.DataFrame:
        """완결된 거래만 로드 (exit_date IS NOT NULL)."""
        cols = (
            ["id", "ai_name", "ticker", "entry_date", "exit_date",
             "entry_session", "exit_trigger",
             "realized_pnl", "pnl_pct", "hold_days", "mfe_pct", "mae_pct"]
            + _CORE_FEATURES
            + _CONDITIONAL_FEATURES
        )
        col_sql = ", ".join(cols)

        query = f"""
            SELECT {col_sql}
            FROM trade_pairs
            WHERE ai_name = ?
              AND entry_date BETWEEN ? AND ?
              AND exit_date IS NOT NULL
              AND pnl_pct IS NOT NULL
            ORDER BY entry_date, id
        """
        with sqlite3.connect(self._db_path) as conn:
            df = pd.read_sql_query(query, conn, params=(ai_name, start_date, end_date))

        df["entry_date"] = pd.to_datetime(df["entry_date"])
        df["exit_date"]  = pd.to_datetime(df["exit_date"])
        return df

    def _validate_fill_rates(
        self, df: pd.DataFrame
    ) -> tuple[list[str], dict[str, float]]:
        """
        조건부 피처 채움률 확인. 컬럼별 sentinel(_MISSING_SENTINELS)은 미수집으로 간주.
        채움률 < _FILL_RATE_THRESHOLD인 피처를 제거 목록으로 반환.
        """
        removed: list[str] = []
        fill_rates: dict[str, float] = {}
        n = len(df)

        for col in _CONDITIONAL_FEATURES:
            if col not in df.columns:
                removed.append(col)
                fill_rates[col] = 0.0
                continue
            sentinel = _MISSING_SENTINELS.get(col, -1.0)
            valid = (df[col] != sentinel).sum()
            rate = valid / n if n > 0 else 0.0
            fill_rates[col] = round(rate, 4)

            threshold = _FILL_RATE_OVERRIDES.get(col, _FILL_RATE_THRESHOLD)
            if rate < threshold:
                logger.warning(
                    f"[FeatureExtractor] {col} 채움률 {rate:.1%} < {threshold:.0%} → 제거"
                )
                removed.append(col)
            else:
                logger.info(f"[FeatureExtractor] {col} 채움률 {rate:.1%} → 포함")

        return removed, fill_rates

    def _add_derived_features(self, df: pd.DataFrame, ai_name: str = "") -> pd.DataFrame:
        """파생 피처 계산."""
        # entry_weekday: 진입 날짜 기준 요일 (0=월 ~ 4=금)
        df["entry_weekday"] = df["entry_date"].dt.weekday.astype(float)

        # rsi_cci_cross: RSI<50 AND CCI<-80 동시 — 평균회귀 복합 신호
        df["rsi_cci_cross"] = (
            (df["entry_rsi14"] < 50.0) & (df["entry_cci14"] < -80.0)
        ).astype(float)

        # ── 재무 파생 피처 (DART 데이터 기반) ──────────────────────────────

        # eps_yield: EPS / 진입가 (PER 역수, 음수EPS → 0)
        # 논거: PER보다 ML 안정성 높음 (무한대 없음). Novy-Marx(2013) 수익성 팩터 근거.
        # entry_per sentinel = -1.0, entry_per > 0 → 유효값
        if "entry_per" in df.columns:
            df["eps_yield"] = np.where(
                df["entry_per"] > 0,
                1.0 / df["entry_per"],   # eps_yield = 1/PER = EPS/price
                0.0,
            )
        else:
            df["eps_yield"] = 0.0

        # quality_score: Piotroski-lite 0~5점 복합 품질 지표
        # 논거: Piotroski(2000) 9점 버전을 우리 가용 데이터로 축소.
        #   ROA > 0:    수익성 (+1)
        #   OPM > 5%:   영업 효율 (+1)
        #   D/E < 150%: 저레버리지 (+1)
        #   ROE > 8%:   자본 생산성 (+1)
        #   EPS > 0:    이익 창출 (+1)
        # sentinel: ROA=-999, OPM=-999, D/E=-1, ROE=-999, PER=-1(EPS proxy)
        def _safe_gt(col: str, thresh: float, sentinel: float) -> pd.Series:
            """sentinel을 제외하고 col > thresh 여부 반환 (0/1)."""
            if col not in df.columns:
                return pd.Series(0, index=df.index)
            return ((df[col] != sentinel) & (df[col] > thresh)).astype(float)

        qs = (
            _safe_gt("entry_roa",              0.0,  -999.0) +
            _safe_gt("entry_operating_margin", 5.0,  -999.0) +
            # D/E < 150: sentinel=-1, 유효값은 0 이상 → (D/E != -1) AND (D/E < 150)
            (((df["entry_debt_equity"] != -1.0) & (df["entry_debt_equity"] < 150.0)).astype(float)
             if "entry_debt_equity" in df.columns else pd.Series(0.0, index=df.index)) +
            _safe_gt("entry_roe",   8.0,  -999.0) +
            # EPS proxy: entry_per > 0 → EPS > 0
            (_safe_gt("entry_per",  0.0,   -1.0))
        )
        df["quality_score"] = qs.clip(0, 5)

        # debt_stress_flag: 재무 불안정 경고
        # 논거: Asness et al.(2013) Quality Minus Junk — 고레버리지/적자 기업의
        #   브레이크아웃/모멘텀은 지속률 낮음. HunterAI 패널티 피처로 활용.
        debt_stress = pd.Series(False, index=df.index)
        if "entry_debt_equity" in df.columns:
            debt_stress |= (
                (df["entry_debt_equity"] != -1.0) &
                (df["entry_debt_equity"] > 250.0)
            )
        if "entry_roa" in df.columns:
            debt_stress |= (
                (df["entry_roa"] != -999.0) &
                (df["entry_roa"] < -10.0)
            )
        df["debt_stress_flag"] = debt_stress.astype(float)

        # StatAI 평균회귀 역전 피처 — ML이 낮은 RSI/BB를 긍정 신호로 인식하도록
        if ai_name == "StatisticalAI":
            if "entry_rsi14" in df.columns:
                df["entry_rsi_inv"] = 100.0 - df["entry_rsi14"]
            if "entry_bb_pct" in df.columns:
                df["entry_bb_oversold"] = (1.0 - df["entry_bb_pct"]).clip(lower=0.0)
            if "entry_consec_down" in df.columns:
                df["entry_consec_down_pos"] = df["entry_consec_down"].clip(lower=0.0)
            rsi_inv = df.get("entry_rsi_inv", pd.Series(50.0, index=df.index)) / 100.0
            bb_ov   = df.get("entry_bb_oversold", pd.Series(0.5, index=df.index))
            cd_pos  = df.get("entry_consec_down_pos", pd.Series(0.0, index=df.index)).clip(upper=5.0) / 5.0
            df["stat_oversold_score"] = (0.4 * rsi_inv + 0.3 * bb_ov + 0.3 * cd_pos).clip(0.0, 1.0)

        return df

    def _add_labels(self, df: pd.DataFrame, ai_name: str) -> pd.DataFrame:
        """레이블 컬럼 추가."""
        # win: 수익 여부 (pnl_pct > 0)
        df["win"] = (df["pnl_pct"] > 0.0).astype(int)

        # rr_hit: AI별 목표 수익률 달성 여부
        threshold = _RR_HIT_THRESHOLDS.get(ai_name, 3.0)
        df["rr_hit"] = (df["pnl_pct"] > threshold).astype(int)

        return df

    def _impute_sentinels(
        self, df: pd.DataFrame, feature_cols: list[str]
    ) -> pd.DataFrame:
        """
        sentinel 및 NaN을 중립값으로 대체.
        각 컬럼의 sentinel은 _MISSING_SENTINELS 참조, 대체값은 아래 매핑 사용.
        - entry_rsi14 / entry_weekly_rsi → 50.0 (중립 RSI)
        - entry_cci14 → 0.0
        - entry_bb_pct → 0.5 (밴드 중간)
        - DART 재무비율 (roe, npm, revgr) → 0.0
        - entry_debt_equity → 0.0
        - 나머지 sentinel → 0.0
        """
        # sentinel → 대체값 매핑 (sentinel 값은 _MISSING_SENTINELS에서 읽음)
        impute_defaults: dict[str, float] = {
            "entry_rsi14":              50.0,
            "entry_weekly_rsi":         50.0,
            "entry_cci14":              0.0,
            "entry_bb_pct":             0.5,
            "entry_roe":                0.0,
            "entry_debt_equity":        0.0,
            "entry_dividend_yield":     0.0,
            "entry_net_profit_margin":  0.0,
            "entry_revenue_growth_yoy": 0.0,
            "entry_roa":                0.0,
            "entry_operating_margin":   0.0,
        }
        for col in feature_cols:
            if col not in df.columns:
                continue
            sentinel = _MISSING_SENTINELS.get(col, -1.0)
            default  = impute_defaults.get(col, 0.0)

            # entry_per/entry_pbr: 중앙값으로 대체 (0은 실존 PER/PBR로 부적절)
            if col in ("entry_per", "entry_pbr"):
                valid_vals = df.loc[df[col] != sentinel, col]
                if len(valid_vals) > 0:
                    default = float(valid_vals.median())

            df[col] = df[col].replace(sentinel, default)
            df[col] = df[col].fillna(default)

        return df

    # ──────────────────────────────────────────────────────────────────────
    # Convenience: 전체 AI 요약
    # ──────────────────────────────────────────────────────────────────────

    def summarize_all(
        self, start_date: str = "2025-04-09", end_date: str = "2026-04-14"
    ) -> pd.DataFrame:
        """4개 AI별 채움률 + 샘플 수 + 승률 요약 DataFrame 반환."""
        rows = []
        for ai in ["EmotionalAI", "StatisticalAI", "SwingAI", "HunterAI"]:
            try:
                r = self.extract(ai, start_date, end_date, min_samples=1)
                row = {
                    "ai_name": ai,
                    "samples": len(r.df),
                    "win_rate": round(r.df["win"].mean() * 100, 1),
                    "rr_hit_rate": round(r.df["rr_hit"].mean() * 100, 1),
                    "feature_count": len(r.feature_cols),
                    "removed_features": ", ".join(r.removed_features) or "-",
                }
                rows.append(row)
            except Exception as e:
                logger.error(f"[FeatureExtractor] {ai} 요약 실패: {e}")
        return pd.DataFrame(rows)
