"""
KoreaMarketScanner — Bottom-up quant scanner for StatisticalAI.

Scans a curated liquid KRX universe using pure Price Action + Volume,
completely independent of the top-down US sentiment universe.

Pipeline (runs each session):
    Step 1 : Fetch last 25 days OHLCV for all universe tickers via fdr.
             Filter: top half by trading value AND positive daily return
             → momentum_universe
    Step 2 : Volume spike detection — today's vol > 10-day avg × SPIKE_MULT (2.0)
             → spike_candidates
    Step 3 : Pullback probability — MA touch (within 2%) + RSI-5 < 40
             → pullback_score per candidate (0–100)
    Step 4 : Return top TOP_N by pullback_score as ScanCandidate list

Data source: FinanceDataReader (fdr) primary, yfinance fallback.
Parallel fetch: ThreadPoolExecutor to keep scan under ~15 s.
"""

from __future__ import annotations

import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.utils.logger import logger


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

LOOKBACK_DAYS   = 30      # trading days of history to fetch (raised for BB/RSI-14)
SPIKE_MULT      = 2.0     # today's vol must exceed N × 10-day avg
VOL_AVG_WINDOW  = 10      # window for average volume baseline
MA_SHORT        = 10      # short moving average period
MA_LONG         = 20      # long moving average period
MA_TOUCH_PCT    = 0.02    # "touching" the MA = within this fraction
RSI_PERIOD      = 5       # RSI lookback (short-term oversold detection)
RSI_OVERSOLD    = 40.0    # RSI below this = oversold in an uptrend
TOP_N           = 8       # maximum candidates returned per scan (raised from 5)
FETCH_WORKERS   = 12      # parallel fdr fetch threads (raised for larger universe)
FETCH_TIMEOUT   = 15      # seconds — individual ticker fetch timeout

# Expanded liquid KRX universe — ~120 tickers.
# KOSPI blue-chips + KOSDAQ volatile mid-small caps + theme stocks.
# Covers: 반도체, 2차전지, AI/플랫폼, 바이오, 에너지, 방산, K-뷰티, 로봇 등.
# fdr.StockListing('KRX') is currently broken (API change), so we maintain
# this manually; update seasonally as liquidity rankings shift.
LIQUID_UNIVERSE: List[str] = [
    # ── KOSPI 대형주 — BLUE CHIPS ──────────────────────────────────────────
    "005930",  # 삼성전자
    "000660",  # SK하이닉스
    "005380",  # 현대차
    "000270",  # 기아
    "051910",  # LG화학
    "006400",  # 삼성SDI
    "105560",  # KB금융
    "055550",  # 신한지주
    "086790",  # 하나금융지주
    "316140",  # 우리금융지주
    "032830",  # 삼성생명
    "028260",  # 삼성물산
    "034730",  # SK Inc.
    "066570",  # LG전자
    "012330",  # 현대모비스
    "017670",  # SK텔레콤
    "030200",  # KT
    "033780",  # KT&G
    "086280",  # 현대글로비스
    "011200",  # HMM (해운)

    # ── 반도체 — SEMICONDUCTOR ────────────────────────────────────────────
    "000990",  # DB하이텍
    "042700",  # 한미반도체
    "066970",  # LG이노텍
    "005290",  # 원익IPS
    "102710",  # 이오테크닉스
    "240810",  # 원익QnC
    "108320",  # LX세미콘

    # ── 2차전지 / EV ──────────────────────────────────────────────────────
    "373220",  # LG에너지솔루션
    "086520",  # 에코프로비엠 (KOSDAQ 고변동)
    "247540",  # 에코프로 (KOSDAQ 고변동)
    "003670",  # POSCO Future M
    "361610",  # SK IE Technology
    "278470",  # 에코프로HN
    "298040",  # 효성첨단소재
    "009830",  # 한화솔루션 (태양광)

    # ── AI / 플랫폼 / 인터넷 ─────────────────────────────────────────────
    "035420",  # NAVER
    "035720",  # 카카오
    "259960",  # 크래프톤 (PUBG)
    "181710",  # NHN
    "323410",  # 카카오뱅크 (KOSDAQ 중형)
    "377300",  # 카카오페이 (고변동)
    "032640",  # LG유플러스

    # ── 게임 / 소프트웨어 ─────────────────────────────────────────────────
    "036570",  # NCSoft
    "263750",  # 펄어비스 (KOSDAQ)
    "112040",  # 위메이드 (P2E, 고변동 KOSDAQ)
    "293490",  # 카카오게임즈 (KOSDAQ)
    "095660",  # 네오위즈 (KOSDAQ)
    "251270",  # 넷마블

    # ── 바이오 / 헬스케어 ────────────────────────────────────────────────
    "068270",  # 셀트리온
    "207940",  # 삼성바이오로직스
    "326030",  # SK바이오사이언스
    "145020",  # 휴젤
    "091990",  # 셀트리온헬스케어 (KOSDAQ)
    "196170",  # 알테오젠 (KOSDAQ 고변동)
    "000100",  # 유한양행
    "128940",  # 한미약품
    "285130",  # SK바이오팜

    # ── 에너지 / 정유 ──────────────────────────────────────────────────────
    "096770",  # SK이노베이션
    "010950",  # S-Oil
    "078930",  # GS홀딩스
    "097950",  # CJ제일제당
    "051600",  # 한국전력

    # ── 조선 / 방산 ────────────────────────────────────────────────────────
    "009540",  # HD한국조선해양
    "010140",  # 삼성중공업
    "042660",  # 한화오션
    "329180",  # HD현대중공업
    "267250",  # HD현대 (조선지주)
    "267260",  # HD현대일렉트릭 (전력기기, 고변동)
    "012450",  # 한화에어로스페이스 (방산 대장)
    "047810",  # 한국항공우주(KAI)
    "082740",  # 한화시스템
    "000880",  # 한화

    # ── 자동차 부품 / 모빌리티 ────────────────────────────────────────────
    "204320",  # 만도 (ADAS/전동화)
    "023810",  # 인지컨트롤스
    "064960",  # S&T모티브

    # ── 엔터테인먼트 / K-POP ─────────────────────────────────────────────
    "035900",  # JYP엔터
    "352820",  # 하이브
    "122870",  # YG엔터
    "041510",  # SM엔터

    # ── 철강 / 소재 ───────────────────────────────────────────────────────
    "005490",  # POSCO홀딩스
    "004370",  # 조선내화
    "357780",  # Solus Advanced Materials

    # ── 소비재 / 유통 ──────────────────────────────────────────────────────
    "004990",  # 롯데케미칼
    "069960",  # 현대백화점
    "139480",  # 이마트
    "180640",  # 한진칼 (항공/물류 지주, 고변동)
    "086280",  # 현대글로비스 (물류) — 중복 허용

    # ── K-뷰티 / 생활소비재 ── (테마 섹터) ───────────────────────────────
    "090430",  # 아모레퍼시픽
    "002790",  # 아모레G
    "044790",  # 코스맥스 (OEM/ODM 1위, KOSDAQ)
    "066310",  # 코스메카코리아 (KOSDAQ 소형 변동)
    "214150",  # 클래시스 (의료미용기기, KOSDAQ 고변동)
    "304770",  # 에이피알 (뷰티디바이스, KOSDAQ)

    # ── 로봇 / AI 하드웨어 ── (테마 섹터) ────────────────────────────────
    "277810",  # 레인보우로보틱스 (로봇 테마 KOSDAQ, 고변동)
    "131890",  # 테스나 (반도체 테스트, KOSDAQ)
    "305090",  # 마이크로디지탈 (소형 로봇)
    "288330",  # 브이원텍 or 바이브컴퍼니 (AI KOSDAQ)

    # ── 금융 / 보험 부가 ──────────────────────────────────────────────────
    "316140",  # 우리금융 (중복 허용)
    "000810",  # 삼성화재
    "001450",  # 현대해상
]

# Deduplicate while preserving order
LIQUID_UNIVERSE = list(dict.fromkeys(LIQUID_UNIVERSE))


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class ScanCandidate:
    """
    One ticker that passed the bottom-up scanner pipeline.

    All fields are computed from raw OHLCV — no sentiment, no top-down context.
    """
    ticker:           str
    pullback_score:   float   # composite score 0–100 (higher = better entry)
    volume_ratio:     float   # today_vol / 10-day avg (e.g. 2.8 = spike)
    ma_touch_pct:     float   # fractional distance to the nearest MA (0 = touching)
    rsi_5:            float   # 5-day RSI at time of scan
    daily_return:     float   # today's return fraction (e.g. 0.032 = +3.2%)
    trading_value:    float   # Close × Volume in KRW
    above_ma20:       bool    # price > 20-day MA (uptrend confirmed)
    reason:           str     # one-line narrative for the Aggregator debate log


# ---------------------------------------------------------------------------
# KoreaMarketScanner
# ---------------------------------------------------------------------------

class KoreaMarketScanner:
    """
    Independent bottom-up quant scanner.

    Used exclusively by StatisticalAI — it bypasses the top-down US-sentiment
    universe and discovers momentum/pullback candidates from raw price action.

    Thread-safe: instantiate once per AITrader cycle; scan() is reentrant.
    """

    # ── OHLCV fetch ────────────────────────────────────────────────────────────

    def _fetch_one(self, ticker: str, start: str, end: str) -> Tuple[str, Optional[pd.DataFrame]]:
        """Fetch one ticker via fdr with yfinance fallback."""
        try:
            import FinanceDataReader as fdr
            df = fdr.DataReader(ticker, start, end)
            if df is not None and not df.empty:
                df.columns = [c.lower() for c in df.columns]
                if "close" not in df.columns and "price" in df.columns:
                    df = df.rename(columns={"price": "close"})
                return ticker, df
        except Exception:
            pass  # fall through to yfinance

        try:
            import yfinance as yf
            import pandas as pd
            yf_sym = f"{ticker}.KS"
            # yf.Ticker().history() 사용: 티커 객체별 독립 상태 — 세션 오염 없음
            _tkr = yf.Ticker(yf_sym)
            try:
                df = _tkr.history(start=start, end=end, auto_adjust=True, actions=False)
            except Exception:
                df = None

            if df is None or df.empty:
                try:
                    df = _tkr.history(start=start, end=end, auto_adjust=False, actions=False)
                except Exception:
                    df = None

            if df is not None and not df.empty:
                # tz-aware 인덱스를 안전하게 트림
                _trim_idx = pd.to_datetime(df.index, utc=True).tz_convert(None)
                df = df[_trim_idx <= pd.Timestamp(end)]
                df.columns = [c.lower() for c in df.columns]
                if not df.empty:
                    return ticker, df
        except Exception:
            pass

        return ticker, None

    def _fetch_all(self, tickers: List[str]) -> Dict[str, pd.DataFrame]:
        """Parallel fetch for all tickers. Returns {ticker: DataFrame}."""
        end   = datetime.date.today()
        start = (end - datetime.timedelta(days=LOOKBACK_DAYS * 2)).strftime("%Y-%m-%d")
        end_s = end.strftime("%Y-%m-%d")

        results: Dict[str, pd.DataFrame] = {}
        with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
            futures = {pool.submit(self._fetch_one, t, start, end_s): t
                       for t in tickers}
            for fut in as_completed(futures, timeout=60):
                ticker, df = fut.result()
                if df is not None and len(df) >= LOOKBACK_DAYS // 2:
                    results[ticker] = df
        return results

    # ── Signal helpers ─────────────────────────────────────────────────────────

    @staticmethod
    def _rsi(closes: pd.Series, period: int = RSI_PERIOD) -> float:
        """Simple RSI without ta-lib."""
        delta = closes.diff().dropna()
        if len(delta) < period:
            return 50.0
        gains = delta.clip(lower=0).tail(period)
        losses = (-delta.clip(upper=0)).tail(period)
        avg_gain = float(gains.mean())
        avg_loss = float(losses.mean())
        if avg_loss < 1e-10:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))

    @staticmethod
    def _trading_value(df: pd.DataFrame) -> float:
        """Latest close × volume as proxy for trading value (KRW)."""
        close_col = "close" if "close" in df.columns else "price"
        vol_col   = "volume" if "volume" in df.columns else "vol"
        if close_col not in df.columns or vol_col not in df.columns:
            return 0.0
        return float(df[close_col].iloc[-1] * df[vol_col].iloc[-1])

    # ── Main scan pipeline ─────────────────────────────────────────────────────

    def scan(self, session: str = "MORNING") -> List[ScanCandidate]:
        """
        Run the full 4-step bottom-up scan.

        Returns up to TOP_N ScanCandidates sorted by pullback_score descending.
        Returns [] on data failure (caller handles gracefully).
        """
        logger.info(
            f"[KoreaMarketScanner] Scanning {len(LIQUID_UNIVERSE)} liquid tickers "
            f"(session={session})..."
        )

        # ── Step 1: Fetch + momentum universe filter ───────────────────────────
        raw_data = self._fetch_all(LIQUID_UNIVERSE)
        if not raw_data:
            logger.warning("[KoreaMarketScanner] No data fetched — scan aborted.")
            return []

        close_col = "close"
        vol_col   = "volume"

        daily_returns: Dict[str, float] = {}
        trading_values: Dict[str, float] = {}

        for ticker, df in raw_data.items():
            if len(df) < 2:
                continue
            cc = close_col if close_col in df.columns else "price"
            vc = vol_col   if vol_col   in df.columns else "vol"
            if cc not in df.columns or vc not in df.columns:
                continue
            closes = df[cc].dropna()
            vols   = df[vc].fillna(0)
            if len(closes) < 2 or closes.iloc[-2] == 0:
                continue
            daily_returns[ticker]  = float(closes.iloc[-1] / closes.iloc[-2] - 1.0)
            trading_values[ticker] = float(closes.iloc[-1] * vols.iloc[-1])

        if not daily_returns:
            logger.warning("[KoreaMarketScanner] Step 1: no return data — scan aborted.")
            return []

        # Top half by trading value (liquidity filter)
        tv_median  = float(np.median(list(trading_values.values())))
        liquid_set = {t for t, tv in trading_values.items() if tv >= tv_median}

        # Top half by daily return (momentum filter — positive bias)
        ret_median = float(np.median(list(daily_returns.values())))
        momentum_set = {t for t, r in daily_returns.items() if r >= ret_median}

        momentum_universe = liquid_set & momentum_set

        logger.info(
            f"[KoreaMarketScanner] Step 1: {len(raw_data)} fetched → "
            f"liquid={len(liquid_set)} | momentum={len(momentum_set)} | "
            f"intersection={len(momentum_universe)}"
        )

        if not momentum_universe:
            logger.warning("[KoreaMarketScanner] Step 1: empty momentum universe.")
            return []

        # ── Step 2: Volume spike detection ────────────────────────────────────
        spike_candidates: List[str] = []
        spike_ratios: Dict[str, float] = {}

        for ticker in momentum_universe:
            df = raw_data[ticker]
            vc = vol_col if vol_col in df.columns else "vol"
            if vc not in df.columns or len(df) < VOL_AVG_WINDOW + 1:
                continue
            vols = df[vc].fillna(0)
            today_vol   = float(vols.iloc[-1])
            avg_vol_10  = float(vols.iloc[-(VOL_AVG_WINDOW + 1):-1].mean())
            if avg_vol_10 < 1:
                continue
            ratio = today_vol / avg_vol_10
            if ratio >= SPIKE_MULT:
                spike_candidates.append(ticker)
                spike_ratios[ticker] = ratio

        logger.info(
            f"[KoreaMarketScanner] Step 2: {len(spike_candidates)} volume spike candidates "
            f"(today_vol > {SPIKE_MULT}× 10-day avg)"
        )

        if not spike_candidates:
            # Relax to top-5 by volume ratio so the scan always returns something
            all_ratios = {}
            for ticker in momentum_universe:
                df = raw_data[ticker]
                vc = vol_col if vol_col in df.columns else "vol"
                if vc not in df.columns or len(df) < VOL_AVG_WINDOW + 1:
                    continue
                vols = df[vc].fillna(0)
                avg_vol_10 = float(vols.iloc[-(VOL_AVG_WINDOW + 1):-1].mean())
                if avg_vol_10 < 1:
                    continue
                all_ratios[ticker] = float(vols.iloc[-1]) / avg_vol_10
            if all_ratios:
                top5 = sorted(all_ratios, key=all_ratios.get, reverse=True)[:TOP_N]
                spike_candidates = top5
                spike_ratios = {t: all_ratios[t] for t in top5}
                logger.info(
                    f"[KoreaMarketScanner] Step 2 relaxed: top-{TOP_N} by volume ratio "
                    f"(no hard spikes today)"
                )

        # ── Step 3: Pullback probability ───────────────────────────────────────
        candidates: List[ScanCandidate] = []

        for ticker in spike_candidates:
            df = raw_data[ticker]
            cc = close_col if close_col in df.columns else "price"
            if cc not in df.columns or len(df) < MA_LONG + 1:
                continue

            closes = df[cc].dropna().astype(float)
            ma10   = float(closes.tail(MA_SHORT).mean())
            ma20   = float(closes.tail(MA_LONG).mean())
            close  = float(closes.iloc[-1])
            rsi5   = self._rsi(closes)

            # Condition A — MA touch score: how close to the nearer MA
            dist_ma10 = abs(close - ma10) / ma10 if ma10 > 0 else 1.0
            dist_ma20 = abs(close - ma20) / ma20 if ma20 > 0 else 1.0
            dist_near = min(dist_ma10, dist_ma20)    # pick the closer support
            # Linear scale: 0 = touching, MA_TOUCH_PCT = edge of zone → score 0
            ma_score = float(max(0.0, 1.0 - dist_near / MA_TOUCH_PCT))

            # Condition B — RSI oversold score: peaks when RSI well below 40
            rsi_score = float(max(0.0, (RSI_OVERSOLD - rsi5) / RSI_OVERSOLD))

            # Combined pullback probability (0–100)
            pullback_score = (0.50 * ma_score + 0.50 * rsi_score) * 100.0

            # Uptrend bonus: if price > MA20, this is a pullback INTO uptrend (ideal)
            above_ma20 = close > ma20
            if above_ma20:
                pullback_score = min(100.0, pullback_score * 1.25)

            # Build reason string
            near_ma_label = "MA10" if dist_ma10 <= dist_ma20 else "MA20"
            reason = (
                f"Vol×{spike_ratios.get(ticker, 0):.1f} spike | "
                f"RSI-5={rsi5:.0f} | "
                f"{near_ma_label} dist={dist_near:.1%} | "
                f"{'↑ above MA20' if above_ma20 else '↓ below MA20'}"
            )

            candidates.append(ScanCandidate(
                ticker        = ticker,
                pullback_score= round(pullback_score, 2),
                volume_ratio  = round(spike_ratios.get(ticker, 1.0), 2),
                ma_touch_pct  = round(dist_near, 4),
                rsi_5         = round(rsi5, 1),
                daily_return  = round(daily_returns.get(ticker, 0.0), 4),
                trading_value = round(trading_values.get(ticker, 0.0), 0),
                above_ma20    = above_ma20,
                reason        = reason,
            ))

        # ── Step 4: Select top N ───────────────────────────────────────────────
        candidates.sort(key=lambda c: c.pullback_score, reverse=True)
        top_candidates = candidates[:TOP_N]

        if top_candidates:
            summary = " | ".join(
                f"{c.ticker}(pb={c.pullback_score:.0f} vol×{c.volume_ratio:.1f})"
                for c in top_candidates
            )
            logger.info(
                f"[KoreaMarketScanner] Step 4: top-{len(top_candidates)} → {summary}"
            )
        else:
            logger.warning("[KoreaMarketScanner] Step 4: no candidates survived scoring.")

        return top_candidates
