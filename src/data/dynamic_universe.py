"""
DynamicUniverseBuilder — 네이버 금융 거래량 상위 N개 종목을 동적 다운로드.

특징:
  - 개별 종목 중심 (레버리지 ETF 제외, US 추종 ETF 제외)
  - 국장 섹터 인버스 ETF는 하락장(global_index < _BEAR_THRESHOLD)에만 선두 편입
  - 상승장에서는 인버스 ETF 유니버스 미편입
  - 네이버 스크래핑 실패 시 korea_universe.UNIVERSE 정적 폴백

Usage:
    builder = DynamicUniverseBuilder()
    tickers = builder.build(top_n=150, global_index=0.35)  # 하락장 → 인버스 ETF 우선
"""

import re
from typing import List

from src.utils.logger import logger

_KRX_RE = re.compile(r"^\d{6}$")

# ── 섹터별 대표 국장 인버스 ETF (전체 11개 섹터 커버) ─────────────────────────
# 한국 시장에 섹터 전용 인버스 ETF가 없으므로 각 섹터 주요 종목의
# 상장 거래소(KOSPI/KOSDAQ) 기반 지수 인버스를 대표로 매핑.
# 1X 인버스만 허용 — 2X(곱버스 252670)는 변동성 과대로 제외.
#
# 사용 ETF:
#   114800 KODEX 인버스          — KOSPI 200 (시총 대형주 중심 섹터)
#   176950 KODEX 코스피100인버스  — KOSPI 100 (중대형 플랫폼/엔터)
#   251340 KODEX 코스닥150선물인버스 — KOSDAQ (중소형 성장주 섹터)
INVERSE_ETF_BY_SECTOR: dict = {
    # KOSPI 200 대형주 섹터
    "SEMICONDUCTOR": ("114800", "KODEX 인버스"),           # 삼성전자·SK하이닉스
    "ENERGY":        ("114800", "KODEX 인버스"),           # SK이노베이션·S-Oil·GS
    "FINANCE":       ("114800", "KODEX 인버스"),           # KB·신한·하나·우리
    "DEFENSE":       ("114800", "KODEX 인버스"),           # 한화에어로스페이스·KAI
    "AUTOMOBILE":    ("114800", "KODEX 인버스"),           # 현대차·기아·현대모비스
    "SHIPBUILDING":  ("114800", "KODEX 인버스"),           # HD한국조선·삼성중공업
    # KOSPI 100 중대형 섹터
    "AI_PLATFORM":   ("176950", "KODEX 코스피100인버스"),  # 네이버·카카오
    "ENTERTAINMENT": ("176950", "KODEX 코스피100인버스"),  # HYBE·JYP·YG
    # KOSDAQ 중심 성장주 섹터
    "BATTERY":       ("251340", "KODEX 코스닥150선물인버스"), # 에코프로비엠·포스코퓨처엠
    "BIO":           ("251340", "KODEX 코스닥150선물인버스"), # 셀트리온·삼성바이오 (코스닥 바이오)
    "PLATFORM":      ("251340", "KODEX 코스닥150선물인버스"), # 크래프톤·펄어비스
    "SOFTWARE":      ("251340", "KODEX 코스닥150선물인버스"), # 위메이드·엔씨소프트·펄어비스
}

# 유니버스 편입용 deduplicated dict (code → name)
INVERSE_ETFS: dict = {
    code: name
    for code, name in INVERSE_ETF_BY_SECTOR.values()
}

# 하락장 판단 임계값 — global_index는 MarketDataEngine에서 [0.80, 1.20]으로 클리핑됨
# 중립값 ≈ 0.925; 0.90 미만 = 약세장 신호
_BEAR_THRESHOLD = 0.90


class DynamicUniverseBuilder:
    """
    네이버 금융 거래량 상위 종목 기반 동적 유니버스 빌더.

    스크래핑 실패 시 korea_universe.UNIVERSE 정적 폴백으로 자동 대체.
    """

    def build(
        self,
        top_n:        int   = 150,
        global_index: float = 0.60,
        date_offset:  int   = 1,          # 하위 호환 — 미사용
    ) -> List[str]:
        """
        거래량 상위 top_n 종목 반환.

        Args:
            top_n:        목표 종목 수
            global_index: 글로벌 시장 지수 [0, 1] — 하락장 판단

        Returns:
            KRX 6자리 종목코드 리스트 (중복 없음)
        """
        # ── 백테스트: 스냅샷 우선 로드 ────────────────────────────────────────
        from src.config.settings import BACKTEST_DATE as _BD
        if _BD is not None:
            from src.data import snapshot_store as _ss
            _date_str = _BD.isoformat()
            _snap = _ss.load_naver_universe(_date_str)
            if _snap is not None and _snap.get("tickers"):
                logger.info(
                    f"[DynamicUniverse] 백테스트 {_date_str} 네이버 유니버스 스냅샷 로드 "
                    f"({len(_snap['tickers'])}종목)"
                )
                return _snap["tickers"]
            # 백테스트 모드에서 스냅샷이 없으면 라이브 스크래핑을 금지한다.
            # 라이브 스크래핑은 오늘(실행일) 기준 종목을 가져오므로 과거 백테스트
            # 날짜와 맞지 않고, DataLoader가 해당 날짜 OHLCV를 찾지 못해
            # 수집률이 급락(~24%)하는 원인이 된다.
            logger.warning(
                f"[DynamicUniverse] 백테스트 {_date_str} 스냅샷 없음 "
                f"— 정적 유니버스 폴백 사용 (라이브 스크래핑 금지)"
            )
            return self._static_fallback()

        tickers = self._fetch_naver(top_n)

        # ── 라이브: 스크래핑 성공 시 스냅샷 저장 ─────────────────────────────
        if _BD is None and tickers:
            try:
                import datetime as _dt
                from src.data import snapshot_store as _ss
                _today_str = _dt.date.today().isoformat()
                _ss.save_naver_universe(_today_str, tickers, {"count": len(tickers), "global_index": global_index})
                logger.debug(f"[DynamicUniverse] 네이버 유니버스 스냅샷 저장 → {_today_str}")
            except Exception:
                pass

        if not tickers:
            logger.warning("[DynamicUniverse] 네이버 스크래핑 실패 — 정적 폴백 사용")
            tickers = self._static_fallback()

        seen: set = set(tickers)

        # ── 하락장에만 국장 인버스 ETF 선두 편입 ────────────────────────────────
        # 상승장에서는 인버스 ETF 미편입 — AI가 역추세 신호를 생성하는 것을 방지
        if global_index < _BEAR_THRESHOLD:
            inv = [t for t in INVERSE_ETFS if t not in seen]
            tickers = inv + tickers
            seen.update(inv)
            sector_summary = ", ".join(
                f"{sec}→{code}"
                for sec, (code, _) in INVERSE_ETF_BY_SECTOR.items()
            )
            logger.info(
                f"[DynamicUniverse] 하락장 감지 (global_index={global_index:.3f}) "
                f"— 섹터별 인버스 ETF {inv} 유니버스 선두 편입 [{sector_summary}]"
            )

        logger.info(f"[DynamicUniverse] 최종 유니버스: {len(tickers)}종목")
        return tickers

    # ── 네이버 금융 스크래핑 ────────────────────────────────────────────────────

    def _fetch_naver(self, top_n: int) -> List[str]:
        """
        네이버 금융 거래량 상위(sise_quant) 스크래핑으로 top_n 종목 수집.
          KOSPI: sosok=0,  KOSDAQ: sosok=1
        ETF 포함, requests 미설치 시 빈 리스트 반환.
        """
        try:
            import requests
            import time
        except ImportError:
            logger.warning("[DynamicUniverse] requests 미설치")
            return []

        logger.info("[DynamicUniverse] 네이버 거래량 상위 스크래핑 중...")
        _HDR = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0",
            "Referer":    "https://finance.naver.com/",
        }
        result: List[str] = []
        seen:   set        = set()

        for sosok in (0, 1):   # 0=KOSPI, 1=KOSDAQ
            market_name = "KOSPI" if sosok == 0 else "KOSDAQ"
            url = f"https://finance.naver.com/sise/sise_quant.naver?sosok={sosok}&page=1"
            try:
                resp = requests.get(url, headers=_HDR, timeout=8)
                resp.encoding = "euc-kr"
                codes = re.findall(r"code=(\d{6})", resp.text)
                for code in codes:
                    if code not in seen:
                        result.append(code)
                        seen.add(code)
                logger.info(f"[DynamicUniverse] 네이버 {market_name} {len(codes)}종목 수집")
                time.sleep(0.3)
            except Exception as exc:
                logger.warning(f"[DynamicUniverse] 네이버 {market_name} 실패: {exc}")

        logger.info(f"[DynamicUniverse] 네이버 거래량 상위 총 {len(result)}종목 수집")
        return result[:top_n]

    # ── Helpers ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _static_fallback() -> List[str]:
        """스크래핑 실패 시 정적 유니버스로 대체."""
        try:
            from src.data.loaders.korea_universe import UNIVERSE
            tickers: List[str] = []
            seen: set = set()
            for lst in UNIVERSE.values():
                for t in lst:
                    if t not in seen:
                        tickers.append(t)
                        seen.add(t)
            return tickers
        except Exception as exc:
            logger.error(f"[DynamicUniverse] 정적 폴백도 실패: {exc}")
            return []
