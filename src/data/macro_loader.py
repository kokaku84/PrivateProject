"""
MacroLoader — Historical US macro data for backtesting without look-ahead bias.

핵심 설계 원칙:
  · KR Date T에 AI가 매수할 때, 직전 미국 영업일(US T-1)의 종가만 사용.
  · yfinance에서 QQQ / SOXX / XLK / NDX / SPX / VIX 일봉을 bulk download하여 per-date 조회.
  · Look-ahead bias = 0: df[df.index.date < kr_date].iloc[-1] 로 미래 데이터 완전 차단.

사용 흐름:
    loader = MacroLoader()
    loader.load("2026-01-01", "2026-03-31")   # 1회 bulk download (캐시)

    snap = loader.get_for_kr_date(date(2026, 3, 21))
    # snap.global_index = 0.72  (QQQ +1.0% → FOMO 모드)
    # snap.vix_trend = "falling"
    # snap.sector_scores["SEMICONDUCTOR"] = 0.85  (SOXX 급등)

    # 백테스트 스냅샷 자동 생성 (USLiveCrawler 경로 활용):
    loader.save_backtest_snapshots(kr_dates)

수익률 → 감성 스코어 변환:
    us_sentiment = clip((pct + 2.0) / 4.0,  0.0, 1.0)
    pct = +2.0% → sentiment = 1.0  (최대 FOMO)
    pct = -2.0% → sentiment = 0.0  (최대 PANIC)
    pct =  0.0% → sentiment = 0.5  (중립)

ETF → 섹터 매핑:
    SOXX  → SEMICONDUCTOR  (반도체 직접 ETF)
    XLK   → AI_PLATFORM    (기술주 ETF)
    QQQ   → global_index + BATTERY/기타 기술주 (나스닥 전반)
    ^GSPC → ENERGY, PLATFORM (비기술주)

VIX trend:
    vix_pct >= +10% → "surging"   (공포 급등)
    vix_pct  <  0%  → "falling"   (공포 완화)
    otherwise       → "neutral"
"""

from __future__ import annotations

import datetime
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from src.utils.logger import logger


# ── 감성 변환 상수 ─────────────────────────────────────────────────────────────

_NDX_FOMO_THRESHOLD     =  2.0   # +2% 이상 → sentiment = 1.0
_NDX_PANIC_THRESHOLD    = -2.0   # -2% 이하 → sentiment = 0.0
_VIX_SURGE_THRESHOLD    = 10.0   # VIX +10% 이상 → "surging"
_VIX_NEUTRAL_LEVEL      = 20.0   # VIX 기준 중립값 (fear_penalty 계산)
_VIX_FEAR_SCALE         = 100.0  # penalty = max(0, (vix - 20) / 100)

# ETF → KR 섹터 직접 매핑 (15개 섹터, None = 데이터 없음 = 해당 섹터 제외)
_SECTOR_ETF_MAP: Dict[str, str] = {
    # Tier 1 (12개) — 직접 인과 관계 확인
    "SOXX": "SEMICONDUCTOR",   # 필라델피아 반도체 → 삼성/SK하이닉스
    "XLK":  "AI_PLATFORM",    # 빅테크 → 네이버/카카오
    "ARKK": "BATTERY",         # ARK EV·배터리 혁신 → LG에너지/삼성SDI
    "XLE":  "ENERGY",          # 국제유가 → S-Oil·SK이노베이션
    "XLF":  "FINANCE",         # 미국 금리·은행 → KB·신한 NIM
    "XLV":  "BIO",             # 글로벌 헬스케어 → 셀트리온·삼성바이오
    "XLC":  "ENTERTAINMENT",   # 글로벌 미디어 → SM·HYBE K-콘텐츠
    "XLY":  "AUTOMOBILE",      # 소비자 지출 → 현대·기아 글로벌 판매
    "ITA":  "DEFENSE",         # 미국 방산 지출 → 한화에어로·KAI
    "VNQ":  "REIT",            # 글로벌 금리 → 국내 리츠 배당
    "XLU":  "UTILITIES",       # 규제·금리 민감 → 한전·KT·SKT
    "XLP":  "CONSUMER_STAPLES",# 방어 소비재 → CJ·오리온
    # Tier 2 (3개) — β 낮음, SectorRouter에서 신뢰도 축소
    "IGV":  "SOFTWARE",        # 글로벌 SW → NCSoft·크래프톤 (β≈0.6)
    "ROBO": "ROBOT_AI_HW",    # 산업용 로봇 → 레인보우로보틱스 (β≈0.5)
    "BDRY": "SHIPBUILDING",    # 해운 화물수요 → 조선 발주 proxy (β≈0.3)
}


# ── 데이터 클래스 ──────────────────────────────────────────────────────────────

@dataclass
class MacroSnapshot:
    """
    한 KR 영업일에 대한 직전 미국 영업일(T-1) 매크로 스냅샷.

    Attributes:
        kr_date:        KR 영업일 (AI 매수 당일)
        us_date:        직전 미국 영업일 (T-1 종가 기준)
        ndx_pct:        나스닥 100 전일 대비 등락률 (%)
        spx_pct:        S&P 500 전일 대비 등락률 (%)
        qqq_pct:        QQQ ETF 전일 대비 등락률 (%) — global_index 주 소스
        soxx_pct:       SOXX ETF 등락률 (%) → SEMICONDUCTOR 섹터 직접 신호
        xlk_pct:        XLK ETF 등락률 (%) → AI_PLATFORM 섹터 직접 신호
        vix_pct:        VIX 전일 대비 등락률 (%)
        vix_level:      VIX 절대값
        us_sentiment:   0.0-1.0 변환 스코어 (QQQ 기반)
        vix_trend:      "surging" | "falling" | "neutral"
        global_index:   0.1-0.95 (GlobalMarketContext.global_index 대체값)
        sector_scores:  섹터별 0.0-1.0 감성 점수 (ETF 기반)
    """
    kr_date:       datetime.date
    us_date:       datetime.date
    ndx_pct:       float
    spx_pct:       float
    qqq_pct:       float          # QQQ ETF — global_index 계산 주 소스
    soxx_pct:      float          # SOXX ETF → SEMICONDUCTOR 직접 신호
    xlk_pct:       float          # XLK ETF  → AI_PLATFORM 직접 신호
    vix_pct:       float
    vix_level:     float
    us_sentiment:  float          # clip((qqq_pct + 2.0) / 4.0, 0, 1)
    vix_trend:     str            # "surging" | "falling" | "neutral"
    global_index:  float          # us_sentiment - vix_fear_penalty
    sector_scores:  Dict[str, float]           = field(default_factory=dict)
    # 섹터 ETF 등락률 전체 (15개, Optional — None = 데이터 없음)
    etf_changes:    Dict[str, Optional[float]] = field(default_factory=dict)
    # ── 추가 거시경제 필드 (2순위 수집 항목) ─────────────────────────────────
    usdkrw:        float = 1300.0  # USD/KRW 환율 (KRW=X)
    usdkrw_pct:    float = 0.0    # USD/KRW 전일 대비 등락률 (%)
    oil_price:     float = 0.0    # WTI 원유 현재가 (CL=F)
    oil_pct:       float = 0.0    # WTI 전일 대비 등락률 (%)
    gold_price:    float = 0.0    # 금 현재가 (GC=F)
    gold_pct:      float = 0.0    # 금 전일 대비 등락률 (%)
    nq_futures_pct: float = 0.0   # 나스닥 선물 등락률 (NQ=F)


# ── 변환 함수 (순수 수학, 외부에서도 사용 가능) ──────────────────────────────

def pct_to_us_sentiment(ndx_pct: float) -> float:
    """
    나스닥 등락률 → EmotionalAI us_sentiment [0.0, 1.0].

    선형 보간: np.clip((ndx_pct + 2.0) / 4.0, 0.0, 1.0)

    Examples:
        +2.0% → 1.0   (최대 FOMO)
        +1.0% → 0.75
         0.0% → 0.5   (중립)
        -1.0% → 0.25
        -2.0% → 0.0   (최대 PANIC)
    """
    return float(np.clip((ndx_pct + 2.0) / 4.0, 0.0, 1.0))


def vix_pct_to_trend(vix_pct: float) -> str:
    """
    VIX 전일 대비 등락률 → 공포 추세 레이블.

    Returns:
        "surging"  — VIX +10% 이상 급등 (공포 폭발)
        "falling"  — VIX 하락 (공포 완화, 리스크온 신호)
        "neutral"  — 그 외
    """
    if vix_pct >= _VIX_SURGE_THRESHOLD:
        return "surging"
    if vix_pct < 0.0:
        return "falling"
    return "neutral"


def compute_global_index(us_sentiment: float, vix_level: float) -> float:
    """
    us_sentiment + VIX 공포 페널티 → GlobalMarketContext.global_index [0.1, 0.95].

    fear_penalty = max(0, (vix_level - 20) / 100)
    global_index = clip(us_sentiment - fear_penalty, 0.1, 0.95)
    """
    fear_penalty = max(0.0, (vix_level - _VIX_NEUTRAL_LEVEL) / _VIX_FEAR_SCALE)
    return float(np.clip(us_sentiment - fear_penalty, 0.1, 0.95))


def compute_sector_scores(
    ndx_pct: float,
    spx_pct: float,
) -> Dict[str, float]:
    """
    지수 등락률 → 섹터별 감성 점수 [0.0, 1.0]. (ETF 데이터 없을 때 fallback)

    기술주 섹터(SEMICONDUCTOR, AI_PLATFORM, BATTERY) → NDX 기반
    비기술주 섹터(ENERGY, PLATFORM) → SPX 기반
    """
    ndx_sent = pct_to_us_sentiment(ndx_pct)
    spx_sent = pct_to_us_sentiment(spx_pct)
    sectors  = ["SEMICONDUCTOR", "AI_PLATFORM", "BATTERY", "ENERGY", "PLATFORM"]
    tech     = frozenset({"SEMICONDUCTOR", "AI_PLATFORM", "BATTERY"})
    return {s: ndx_sent if s in tech else spx_sent for s in sectors}


def compute_sector_scores_etf(
    etf_changes:    Dict[str, Optional[float]],
    nq_futures_pct: float = 0.0,
    vix_change_pct: float = 0.0,
) -> Dict[str, float]:
    """
    ETF 변동률 → KR 섹터 감성 점수 [0.0, 1.0].

    공식 (라이브 USSectorSentimentEngine과 동일):
        raw   = 0.5 * etf_change + 0.3 * nq_futures_pct - 0.2 * vix_change_pct
        score = clip((raw + 5.0) / 10.0, 0.0, 1.0)

    중립점: 모든 입력 0.0 → raw=0 → score=0.5
    ETF None → 해당 섹터를 결과 dict에서 제외 (QQQ fallback 금지).
    domestic-only 섹터(K_BEAUTY 등)는 포함되지 않음.
    """
    result: Dict[str, float] = {}
    for etf, kr_sector in _SECTOR_ETF_MAP.items():
        etf_pct = etf_changes.get(etf)
        if etf_pct is None:
            logger.warning(
                f"[MacroLoader] {etf} 데이터 없음 → {kr_sector} 제외 (fallback 사용 안 함)"
            )
            continue
        raw   = 0.5 * etf_pct + 0.3 * nq_futures_pct - 0.2 * vix_change_pct
        score = float(np.clip((raw + 5.0) / 10.0, 0.0, 1.0))
        result[kr_sector] = round(score, 4)
    return result


# ── MacroLoader 클래스 ─────────────────────────────────────────────────────────

class MacroLoader:
    """
    Historical US macro data loader for backtesting.

    Bulk-downloads NDX/SPX/VIX once, then serves per-KR-date snapshots
    with look-ahead bias = 0.
    """

    # QQQ·SOXX·XLK: ETF 직접 매핑으로 섹터별 정확도 향상
    # ^NDX·^GSPC: fallback 및 cross-check용 유지
    # KRW=X: USD/KRW 환율 (수출주·외국인 수급 영향)
    # CL=F:  WTI 원유 (에너지 섹터 직접 신호)
    # GC=F:  금 (안전자산 선호도 역지표)
    # NQ=F:  나스닥 선물 (미국 정규장 시작 전 감성)
    # 추가: USLiveCrawler._SECTOR_MAP의 모든 섹터 ETF 커버
    TICKERS = [
        # 핵심 지수 (look-ahead 방지 기준 날짜)
        "^NDX", "^GSPC", "^VIX", "QQQ", "SPY",
        # 매크로 지표
        "KRW=X", "CL=F", "GC=F", "NQ=F",
        # Tier 1 섹터 ETF (12개)
        "SOXX",  # SEMICONDUCTOR
        "XLK",   # AI_PLATFORM
        "ARKK",  # BATTERY
        "XLE",   # ENERGY
        "XLF",   # FINANCE
        "XLV",   # BIO
        "XLC",   # ENTERTAINMENT
        "XLY",   # AUTOMOBILE
        "ITA",   # DEFENSE
        "VNQ",   # REIT
        "XLU",   # UTILITIES
        "XLP",   # CONSUMER_STAPLES
        # Tier 2 섹터 ETF (3개, β 낮음)
        "IGV",   # SOFTWARE
        "ROBO",  # ROBOT_AI_HW
        "BDRY",  # SHIPBUILDING
    ]
    # 핵심 지수/지표 — 다운로드 실패 시 스냅샷 생성 불가
    _CORE_TICKERS = {"^NDX", "^GSPC", "^VIX", "QQQ"}
    # 섹터 ETF — _SECTOR_ETF_MAP 키 순서와 동일 (15개)
    _SECTOR_ETFS = list(_SECTOR_ETF_MAP.keys())  # SOXX..BDRY (XLB 제거, IGV/ROBO/BDRY 추가)

    def __init__(self) -> None:
        # {ticker: DataFrame(index=date, columns=[open,high,low,close,volume])}
        self._cache: Dict[str, "pd.DataFrame"] = {}
        self._loaded_start: Optional[str] = None
        self._loaded_end:   Optional[str]  = None

    # ── Public API ─────────────────────────────────────────────────────────────

    def load(self, start: str, end: str) -> None:
        """
        NDX / SPX / VIX 일봉 bulk download (1회 호출로 전체 기간 캐시).

        Args:
            start: "YYYY-MM-DD"
            end:   "YYYY-MM-DD"  (inclusive)
        """
        import yfinance as yf
        import pandas as pd

        # end+1 to make the date range inclusive
        _end_excl = (
            datetime.date.fromisoformat(end) + datetime.timedelta(days=1)
        ).isoformat()

        logger.info(f"[MacroLoader] {start} ~ {end} 매크로 데이터 다운로드 중...")
        try:
            raw = yf.download(
                self.TICKERS,
                start=start,
                end=_end_excl,
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                repair=False,
                ignore_tz=True,
                progress=False,
                threads=True,
            )
        except Exception as exc:
            logger.error(f"[MacroLoader] 다운로드 실패: {exc}")
            return

        for ticker in self.TICKERS:
            try:
                if isinstance(raw.columns, pd.MultiIndex):
                    df = raw[ticker].copy()
                else:
                    df = raw.copy()
                df.columns = [c.lower() for c in df.columns]
                df.index   = pd.to_datetime(df.index).tz_localize(None)
                self._cache[ticker] = df.dropna(subset=["close"])
            except Exception as exc:
                logger.warning(f"[MacroLoader] {ticker} 파싱 실패: {exc}")

        self._loaded_start = start
        self._loaded_end   = end
        logger.info(
            f"[MacroLoader] 로드 완료: "
            + ", ".join(f"{t} {len(self._cache.get(t, []))}일" for t in self.TICKERS)
        )

    def get_for_kr_date(self, kr_date: datetime.date) -> MacroSnapshot:
        """
        KR 영업일 입력 → 직전 미국 영업일(T-1)의 매크로 스냅샷 반환.

        Look-ahead bias = 0:
            df[df.index.date < kr_date]  ← 반드시 kr_date 미만(strictly less)
            .iloc[-1]                     ← 마지막 = 직전 미국 영업일

        US 주말/공휴일 자동 처리:
            yfinance는 US 휴장일 행 자체가 없으므로
            < kr_date 범위의 마지막 행이 자동으로 T-1 US 영업일이 됨.

        ETF 우선 원칙:
            QQQ → global_index (나스닥 전반 proxy, NDX보다 실거래 반영)
            SOXX → SEMICONDUCTOR 섹터 직접 신호
            XLK  → AI_PLATFORM 섹터 직접 신호

        Args:
            kr_date: KR 영업일 (AI 매수 당일)

        Returns:
            MacroSnapshot (데이터 없으면 중립값 반환)
        """
        (ndx_pct, spx_pct, qqq_pct, soxx_pct, xlk_pct,
         vix_pct, vix_level, us_date,
         usdkrw, usdkrw_pct, oil_price, oil_pct,
         gold_price, gold_pct, nq_futures_pct,
         etf_changes) = self._fetch_t1(kr_date)

        # QQQ 기반 global_index (look-ahead 0 보장)
        us_sentiment  = pct_to_us_sentiment(qqq_pct if qqq_pct != 0.0 else ndx_pct)
        vix_trend     = vix_pct_to_trend(vix_pct)
        global_index  = compute_global_index(us_sentiment, vix_level)
        # 15개 ETF 직접 매핑 (라이브와 동일 공식: 0.5*etf+0.3*nq-0.2*vix)
        sector_scores = compute_sector_scores_etf(etf_changes, nq_futures_pct, vix_pct)

        return MacroSnapshot(
            kr_date        = kr_date,
            us_date        = us_date,
            ndx_pct        = round(ndx_pct,   4),
            spx_pct        = round(spx_pct,   4),
            qqq_pct        = round(qqq_pct,   4),
            soxx_pct       = round(soxx_pct,  4),
            xlk_pct        = round(xlk_pct,   4),
            vix_pct        = round(vix_pct,   4),
            vix_level      = round(vix_level, 2),
            us_sentiment   = round(us_sentiment, 4),
            vix_trend      = vix_trend,
            global_index   = round(global_index, 4),
            sector_scores  = sector_scores,
            etf_changes    = etf_changes,
            usdkrw         = round(usdkrw, 2),
            usdkrw_pct     = round(usdkrw_pct, 4),
            oil_price      = round(oil_price, 2),
            oil_pct        = round(oil_pct, 4),
            gold_price     = round(gold_price, 2),
            gold_pct       = round(gold_pct, 4),
            nq_futures_pct = round(nq_futures_pct, 4),
        )

    def get_range(
        self,
        kr_dates: List[datetime.date],
    ) -> Dict[datetime.date, MacroSnapshot]:
        """복수 KR 날짜에 대한 스냅샷 일괄 반환."""
        return {d: self.get_for_kr_date(d) for d in kr_dates}

    def save_backtest_snapshots(self, kr_dates: List[datetime.date]) -> int:
        """
        KR 날짜 목록에 대해 MacroSnapshot을 USLiveCrawler 호환 스냅샷으로
        snapshot_store에 저장한다.

        저장 후 USLiveCrawler는 BACKTEST_DATE 모드에서 이 스냅샷을 자동으로
        로드하므로 EmotionalAI가 실제 과거 감성 점수를 사용하게 된다.

        Returns:
            저장 성공한 날짜 수
        """
        from src.data import snapshot_store as _ss

        saved = 0
        for kr_date in kr_dates:
            try:
                snap = self.get_for_kr_date(kr_date)

                # ① US 스냅샷 저장 (ETF 등락률 포함)
                snap_dict = self._to_us_sentiment_dict(snap)
                _ss.save_us_sentiment(kr_date.isoformat(), snap_dict)

                # ② KR 스냅샷 저장 — _load_from_snapshot이 읽는 핵심 파일
                #    global_index + kr_sector_scores + multipliers 주입
                #    multiplier = 0.8 + score * 0.4  → [0.8, 1.2] 범위
                kr_multipliers = {
                    s: round(0.8 + v * 0.4, 4)
                    for s, v in snap.sector_scores.items()
                }

                # community_sentiment: QQQ + VIX + ETF + 네이버 뉴스 복합 감성
                community_sentiment = snap.us_sentiment  # 기본값: QQQ proxy
                try:
                    from src.data.data_crawler import SentimentCrawler
                    from src.core.sentiment.pipeline import SentimentPipelineEngine
                    _crawler = SentimentCrawler()
                    _kr_headlines = _crawler.fetch_naver_news_by_date(kr_date.isoformat(), max_items=30)
                    # 섹터 ETF 등락률 dict (SOXX, XLK, extra_etf_changes 통합)
                    _etf_pcts = {k: v for k, v in snap.etf_changes.items() if v is not None}
                    community_sentiment = SentimentPipelineEngine.compute_composite_sentiment(
                        qqq_pct   = snap.qqq_pct,
                        vix_level = snap.vix_level,
                        vix_pct   = snap.vix_pct,
                        etf_pcts  = _etf_pcts,
                        kr_texts  = _kr_headlines or None,
                    )
                    logger.debug(
                        f"[MacroLoader] {kr_date} 복합 감성: "
                        f"QQQ={snap.qqq_pct:+.2f}%, VIX={snap.vix_level:.1f}, "
                        f"ETFs={len(_etf_pcts)}, KR뉴스={len(_kr_headlines or [])}건 "
                        f"→ {community_sentiment:.3f} (QQQ proxy={snap.us_sentiment:.3f})"
                    )
                except Exception as _ce:
                    logger.debug(f"[MacroLoader] {kr_date} 복합 감성 계산 실패(proxy 사용): {_ce}")

                _ss.save_kr_sentiment(
                    date_str               = kr_date.isoformat(),
                    global_index           = snap.global_index,
                    kr_sector_scores       = snap.sector_scores,
                    kr_sector_multipliers  = kr_multipliers,
                    community_sentiment    = community_sentiment,
                )

                saved += 1
                logger.debug(
                    f"[MacroLoader] {kr_date} 스냅샷 저장 "
                    f"(US {snap.us_date}, QQQ {snap.qqq_pct:+.2f}%, "
                    f"SOXX {snap.soxx_pct:+.2f}%, "
                    f"global_index={snap.global_index:.3f})"
                )
            except Exception as exc:
                logger.warning(f"[MacroLoader] {kr_date} 스냅샷 저장 실패: {exc}")

        logger.info(f"[MacroLoader] 백테스트 스냅샷 {saved}/{len(kr_dates)}일 저장 완료")
        return saved

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _fetch_t1(
        self,
        kr_date: datetime.date,
    ):
        """
        ── 핵심 날짜 처리 로직 ──────────────────────────────────────────────────

        KR Date T → 직전 US 영업일(T-1) 종가 데이터 추출.

        Look-ahead bias 방지:
            df.index.date < kr_date  ← strictly less than (미래 데이터 완전 차단)
            iloc[-1]                 ← 가장 최근 행 = 직전 미국 영업일

        반환: (ndx_pct, spx_pct, qqq_pct, soxx_pct, xlk_pct,
               vix_pct, vix_level, us_date)
        """
        import pandas as pd

        _neutral = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 20.0,
                    kr_date - datetime.timedelta(days=1),
                    1300.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, {})

        ndx_df  = self._cache.get("^NDX")
        spx_df  = self._cache.get("^GSPC")
        vix_df  = self._cache.get("^VIX")
        qqq_df  = self._cache.get("QQQ")
        soxx_df = self._cache.get("SOXX")
        xlk_df  = self._cache.get("XLK")
        krw_df  = self._cache.get("KRW=X")
        oil_df  = self._cache.get("CL=F")
        gold_df = self._cache.get("GC=F")
        nq_df   = self._cache.get("NQ=F")

        # QQQ를 주 참조 지수로 사용, 없으면 NDX fallback
        ref_df = qqq_df if (qqq_df is not None and not qqq_df.empty) else ndx_df
        if ref_df is None or ref_df.empty:
            return _neutral

        # ── 직전 US 영업일 결정 (look-ahead bias = 0) ────────────────────────
        ref_prior = ref_df[ref_df.index.normalize() < pd.Timestamp(kr_date)]
        if ref_prior.empty:
            logger.debug(f"[MacroLoader] {kr_date}: T-1 데이터 없음 → 중립값 반환")
            return _neutral

        us_date_ts = ref_prior.index[-1]
        us_date    = us_date_ts.date()

        def _get_pct(df: Optional["pd.DataFrame"]) -> float:
            """us_date의 전일 대비 등락률(%) 계산. Look-ahead bias = 0."""
            if df is None or df.empty:
                return 0.0
            row = df[df.index.normalize() == pd.Timestamp(us_date)]
            if row.empty:
                return 0.0
            prev = df[df.index.normalize() < pd.Timestamp(us_date)]
            if prev.empty:
                return 0.0
            curr_close = float(row["close"].iloc[-1])
            prev_close = float(prev["close"].iloc[-1])
            if prev_close <= 0:
                return 0.0
            return (curr_close - prev_close) / prev_close * 100.0

        def _get_pct_or_none(df: Optional["pd.DataFrame"]) -> Optional[float]:
            """섹터 ETF용 — df 없거나 해당 날짜 데이터 없으면 None 반환 (sentinel)."""
            if df is None or df.empty:
                return None
            row = df[df.index.normalize() == pd.Timestamp(us_date)]
            if row.empty:
                return None
            prev = df[df.index.normalize() < pd.Timestamp(us_date)]
            if prev.empty:
                return None
            curr_close = float(row["close"].iloc[-1])
            prev_close = float(prev["close"].iloc[-1])
            if prev_close <= 0:
                return None
            return round((curr_close - prev_close) / prev_close * 100.0, 4)

        def _get_level(df: Optional["pd.DataFrame"]) -> float:
            if df is None or df.empty:
                return 20.0
            row = df[df.index.normalize() == pd.Timestamp(us_date)]
            if row.empty:
                return 20.0
            return float(row["close"].iloc[-1])

        ndx_pct   = _get_pct(ndx_df)
        spx_pct   = _get_pct(spx_df)
        qqq_pct   = _get_pct(qqq_df)
        soxx_pct  = _get_pct(soxx_df)
        xlk_pct   = _get_pct(xlk_df)
        vix_pct   = _get_pct(vix_df)
        vix_level = _get_level(vix_df)

        # ── 추가 거시경제 지표 ──────────────────────────────────────────────────
        usdkrw     = _get_level(krw_df) if krw_df is not None else 1300.0
        usdkrw_pct = _get_pct(krw_df)  if krw_df is not None else 0.0
        oil_price  = _get_level(oil_df) if oil_df is not None else 0.0
        oil_pct    = _get_pct(oil_df)   if oil_df is not None else 0.0
        gold_price = _get_level(gold_df) if gold_df is not None else 0.0
        gold_pct   = _get_pct(gold_df)  if gold_df is not None else 0.0
        nq_futures_pct = _get_pct(nq_df) if nq_df is not None else 0.0

        # ── 15개 섹터 ETF 등락률 (Optional — None = 데이터 없음) ──────────────
        etf_changes: Dict[str, Optional[float]] = {}
        for _etf in _SECTOR_ETF_MAP:
            etf_changes[_etf] = _get_pct_or_none(self._cache.get(_etf))

        return (ndx_pct, spx_pct, qqq_pct, soxx_pct, xlk_pct,
                vix_pct, vix_level, us_date,
                usdkrw, usdkrw_pct, oil_price, oil_pct,
                gold_price, gold_pct, nq_futures_pct,
                etf_changes)

    @staticmethod
    def _to_us_sentiment_dict(snap: MacroSnapshot) -> dict:
        """
        MacroSnapshot → snapshot_store.save_us_sentiment() 호환 dict.
        neutral_us_sentiment() 포맷과 동일한 키셋 사용.

        ETF 등락률을 etf_changes에 포함하여 SentimentPipelineEngine이
        SOXX/XLK 기반 섹터 점수를 정확하게 계산하도록 한다.
        """
        return {
            "global_index":        snap.global_index,
            "sector_scores":       snap.sector_scores,
            # ETF 등락률 직접 기록 — SentimentPipelineEngine 섹터 계산용
            "etf_changes": {
                "QQQ": snap.qqq_pct,
                "SPY": snap.spx_pct,
                # 15개 섹터 ETF (None 제외 — 해당 날짜 데이터 없는 ETF는 기록 안 함)
                **{k: v for k, v in snap.etf_changes.items() if v is not None},
            },
            "vix":                 snap.vix_level,
            "vix_change_pct":      snap.vix_pct,
            "nasdaq_change_pct":   snap.ndx_pct,
            "sp500_change_pct":    snap.spx_pct,
            "qqq_change_pct":      snap.qqq_pct,
            "soxx_change_pct":     snap.soxx_pct,
            "xlk_change_pct":      snap.xlk_pct,
            "dow_change_pct":      0.0,
            "nasdaq_futures_pct":  snap.nq_futures_pct,
            "sp500_futures_pct":   0.0,
            "gold_price":          snap.gold_price,
            "gold_change_pct":     snap.gold_pct,
            "usdkrw":              snap.usdkrw,
            "usdkrw_change_pct":   snap.usdkrw_pct,
            "oil_price":           snap.oil_price,
            "oil_change_pct":      snap.oil_pct,
            "copper_change_pct":   0.0,
            "yield_etf_changes":   {},
            "meme_assets":         {},
            "last_market_date":    snap.us_date.isoformat(),
            "_source":             "macro_loader_etf_historical",
            # AI 전용 추가 필드
            "_macro_us_sentiment": snap.us_sentiment,
            "_macro_qqq_pct":      snap.qqq_pct,
            "_macro_soxx_pct":     snap.soxx_pct,
            "_macro_xlk_pct":      snap.xlk_pct,
            "_macro_ndx_pct":      snap.ndx_pct,
            "_macro_vix_trend":    snap.vix_trend,
            "_macro_kr_date":      snap.kr_date.isoformat(),
        }


# ── 모듈 레벨 싱글톤 ────────────────────────────────────────────────────────────

macro_loader = MacroLoader()


# ── 편의 함수 ──────────────────────────────────────────────────────────────────

def prepare_backtest_macro(
    start: str,
    end:   str,
    kr_dates: Optional[List[datetime.date]] = None,
) -> MacroLoader:
    """
    백테스트 시작 전 한 번 호출 — 전체 기간 매크로 데이터를 로드하고
    각 KR 날짜에 대한 USLiveCrawler 호환 스냅샷을 저장한다.

    Usage:
        loader = prepare_backtest_macro("2026-01-01", "2026-03-31")
        # 이후 BACKTEST_DATE를 설정하고 pipeline을 실행하면
        # EmotionalAI가 자동으로 과거 미국감성 점수를 사용한다.

    Args:
        start:    시작일 "YYYY-MM-DD"
        end:      종료일 "YYYY-MM-DD"
        kr_dates: 저장할 KR 날짜 목록 (None이면 start~end 전 영업일)

    Returns:
        로드 완료된 MacroLoader 인스턴스
    """
    loader = MacroLoader()
    loader.load(start, end)

    if kr_dates is None:
        # 기간 내 전체 영업일 생성 (주말 제외)
        s = datetime.date.fromisoformat(start)
        e = datetime.date.fromisoformat(end)
        kr_dates = []
        cur = s
        while cur <= e:
            if cur.weekday() < 5:   # Mon-Fri
                kr_dates.append(cur)
            cur += datetime.timedelta(days=1)

    loader.save_backtest_snapshots(kr_dates)
    return loader
