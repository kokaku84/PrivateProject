"""
investor_flow_loader.py — pykrx 외국인·기관 수급 데이터 수집 및 스냅샷 저장.

목적:
  HunterAI가 거래량 폭발을 감지할 때 "누가 사는가"를 파악:
    · 외국인+기관 동반 순매수 + 거래량 폭발 → 신뢰할 수 있는 브레이크아웃
    · 개인만 거래량 폭발 → 단기 펌프 위험 → 신호 감쇄

수집 데이터:
  pykrx.stock.get_market_trading_value_by_investor(date, date, ticker)
    → 외국인합계(foreign), 기관합계(inst), 개인(retail) 매수/매도 금액

저장 형식 (data/snapshots/investor_flow_YYYY-MM-DD.json):
  {
    "ticker": {
      "foreign_net":   int,   # 외국인 순매수 (원, 양수=순매수)
      "inst_net":      int,   # 기관 순매수 (원)
      "retail_net":    int,   # 개인 순매수 (원)
      "foreign_ratio": float, # 외국인 매수/(매수+매도) [0,1]
      "inst_ratio":    float, # 기관 매수/(매수+매도) [0,1]
    }
  }

사용 방법:
  from src.data.investor_flow_loader import InvestorFlowLoader
  loader = InvestorFlowLoader()
  data = loader.load_for_date("2026-03-03", tickers=["005930", "000660"])
  # data: {"005930": {"foreign_net": 1.2e10, ...}, ...}

  # 백테스트 스냅샷 일괄 생성:
  loader.build_snapshots("2026-03-01", "2026-03-31", tickers)
"""
from __future__ import annotations

import datetime
from typing import Dict, List, Optional

from src.utils.logger import logger


# ── 편의 상수 ─────────────────────────────────────────────────────────────────
_FOREIGN_COL = "외국인합계"
_INST_COL    = "기관합계"
_RETAIL_COL  = "개인"

_COL_BUY  = "매수"
_COL_SELL = "매도"
_COL_NET  = "순매수"


def _safe_int(val) -> int:
    try:
        return int(val)
    except Exception:
        return 0


def _ratio(buy: int, sell: int) -> float:
    total = buy + sell
    return round(buy / total, 4) if total > 0 else 0.5


class InvestorFlowLoader:
    """
    pykrx 외국인·기관 수급 로더.

    - load_for_date(): 단일 날짜, 지정 종목 수급 수집
    - build_snapshots(): 날짜 범위 × 전 종목 일괄 수집 및 스냅샷 저장
    """

    def load_for_date(
        self,
        date_str: str,
        tickers: List[str],
        use_cache: bool = True,
    ) -> Dict[str, dict]:
        """
        단일 날짜, 지정 종목 목록의 외국인·기관 수급 반환.

        스냅샷 파일이 있으면 캐시에서 로드 (pykrx 호출 생략).

        Args:
            date_str: "YYYY-MM-DD"
            tickers:  KRX 6자리 코드 목록
            use_cache: True면 기존 스냅샷 먼저 확인

        Returns:
            {ticker: {"foreign_net": int, "inst_net": int, ...}} or {}
        """
        from src.data import snapshot_store as _ss

        # ── 캐시 확인 ──────────────────────────────────────────────────────────
        if use_cache:
            cached = _ss.load_investor_flow(date_str)
            if cached:
                return cached

        result = self._fetch_from_pykrx(date_str, tickers)

        if result:
            _ss.save_investor_flow(date_str, result)
            logger.info(
                f"[InvestorFlow] {date_str} 수급 스냅샷 저장: {len(result)}종목"
            )
        return result

    def build_snapshots(
        self,
        start: str,
        end: str,
        tickers: Optional[List[str]] = None,
        overwrite: bool = False,
    ) -> int:
        """
        날짜 범위 × 종목 목록에 대해 수급 스냅샷 일괄 생성.

        Args:
            start:     "YYYY-MM-DD"
            end:       "YYYY-MM-DD"
            tickers:   None → settings에서 전체 KRX 유니버스 사용
            overwrite: False → 기존 스냅샷 있는 날짜 스킵

        Returns:
            저장 성공한 날짜 수
        """
        from src.data import snapshot_store as _ss

        if tickers is None:
            tickers = self._get_universe_tickers()

        dates = _business_days(start, end)
        saved = 0

        for date_str in dates:
            if not overwrite and _ss.load_investor_flow(date_str):
                logger.debug(f"[InvestorFlow] {date_str} 스냅샷 이미 존재, 스킵")
                continue

            result = self._fetch_from_pykrx(date_str, tickers)
            if result:
                _ss.save_investor_flow(date_str, result)
                saved += 1
                logger.info(
                    f"[InvestorFlow] {date_str} 저장 완료: {len(result)}종목"
                )
            else:
                logger.debug(f"[InvestorFlow] {date_str} 데이터 없음 (휴장일?)")

        logger.info(f"[InvestorFlow] 일괄 생성 완료: {saved}/{len(dates)}일")
        return saved

    # ── 내부 메서드 ────────────────────────────────────────────────────────────

    def _fetch_from_pykrx(
        self, date_str: str, tickers: List[str]
    ) -> Dict[str, dict]:
        """
        종목별 외국인·기관 수급 수집.

        KRX data.krx.co.kr API(MDCSTAT02301)는 로그인 세션 필요(403/LOGOUT 응답).
        pykrx 공개 함수도 동일 엔드포인트 사용 → 실패.

        대안: Naver Finance frgn.naver 페이지에서 외국인/기관 순매매량(주) 스크래핑.
          - data: 날짜별 기관·외국인 순매매량(shares)
          - KRW 환산: 순매매량(주) × 종가
          - foreign_ratio / inst_ratio: 순매수 여부 기반 근사치 (0.65/0.35)
          - retail_net: -(외국인 + 기관) 근사 (시장 총합 ≈ 0 원칙)
        """
        result = self._fetch_from_naver(date_str, tickers)
        return result

    def _fetch_from_naver(
        self, date_str: str, tickers: List[str]
    ) -> Dict[str, dict]:
        """
        Naver Finance frgn.naver 페이지에서 외국인·기관 순매매량 수집.

        URL: https://finance.naver.com/item/frgn.naver?code={ticker}&page={n}
        테이블 컬럼: 날짜 | 종가 | 전일비 | 등락률 | 거래량 | 기관순매매량 | 외국인순매매량 | ...

        페이징:
          - 페이지당 20일치. page=1 → 최신 20일, page=2 → 이전 20일
          - 최대 page=2까지 탐색 (약 40일 커버)
        """
        import re
        import time

        try:
            import requests
            from bs4 import BeautifulSoup
        except ImportError:
            logger.warning("[InvestorFlow] requests/beautifulsoup4 미설치 — 수급 수집 불가")
            return {}

        _date_naver = date_str.replace("-", ".")   # "2026.03.27"
        _headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://finance.naver.com/",
        }
        result: Dict[str, dict] = {}

        # pykrx batch 시총 조회 (날짜당 1 call, 전 종목 시총 dict 확보)
        _market_cap_map: dict = {}
        try:
            from pykrx import stock as _pykrx_mc
            _ymd = date_str.replace("-", "")
            _df_cap = _pykrx_mc.get_market_cap_by_ticker(_ymd)
            if _df_cap is not None and not _df_cap.empty and "시가총액" in _df_cap.columns:
                _market_cap_map = {str(t): int(v) for t, v in _df_cap["시가총액"].items()}
        except Exception as _mc_exc:
            logger.warning(f"[InvestorFlow] {date_str} pykrx 시총 batch 실패: {_mc_exc}")

        def _parse_int(s: str) -> int:
            cleaned = re.sub(r"[^-\d]", "", s.replace(",", ""))
            return int(cleaned) if cleaned else 0

        # Calculate page range: Naver shows 20 rows/page (newest first)
        # Estimate starting page based on how many trading days ago the date is
        # Note: use real datetime to avoid FakeDate patching in backtest mode
        try:
            import datetime as _dt
            _target = _dt.date.fromisoformat(date_str)
            _today_real = _dt.date.today()
            _cal_days = (_today_real - _target).days
            _est_page = max(1, int(_cal_days * 5 / 7) // 20)
        except Exception:
            _est_page = 1
        _pages_to_check = list(range(max(1, _est_page - 1), _est_page + 3))

        def _fetch_page(ticker: str, page: int):
            """단일 페이지 fetch. (soup, resp) 또는 (None, None) 반환."""
            url = f"https://finance.naver.com/item/frgn.naver?code={ticker}&page={page}"
            for attempt in range(3):
                try:
                    resp = requests.get(url, headers=_headers, timeout=10)
                    resp.encoding = "euc-kr"  # EUC-KR 명시 (미지정 시 날짜 비교 오류)
                    soup = BeautifulSoup(resp.content, "html.parser", from_encoding="euc-kr")
                    return soup
                except Exception as _e:
                    if attempt < 2:
                        time.sleep(0.3 * (attempt + 1))
                    else:
                        logger.debug(f"[InvestorFlow] {ticker} page={page} 시도{attempt+1} 실패: {_e}")
            return None

        def _parse_table(soup) -> list:
            """type2 클래스 기반 테이블 행 추출 (인덱스 하드코딩 제거)."""
            # class="type2"가 정확한 수급 테이블. 없으면 4번째 테이블 fallback.
            table = soup.find("table", {"class": "type2"})
            if table is None:
                tables = soup.find_all("table")
                table = tables[3] if len(tables) > 3 else None
            return table.find_all("tr") if table else []

        def _fetch_ticker(ticker: str) -> tuple:
            """단일 종목 수급 수집. (ticker, data_dict | None) 반환."""
            for page in _pages_to_check:
                soup = _fetch_page(ticker, page)
                if soup is None:
                    break
                try:
                    rows = _parse_table(soup)
                    for row in rows:
                        cols = [td.get_text(strip=True) for td in row.find_all("td")]
                        if not cols or cols[0] != _date_naver:
                            continue

                        # cols[0]=날짜, [1]=종가, [2]=전일비, [3]=등락률,
                        # [4]=거래량, [5]=기관순매매량, [6]=외국인순매매량
                        close_price = _parse_int(cols[1]) if len(cols) > 1 else 0
                        inst_shares = _parse_int(cols[5]) if len(cols) > 5 else 0
                        frgn_shares = _parse_int(cols[6]) if len(cols) > 6 else 0

                        inst_net_krw = inst_shares * close_price
                        frgn_net_krw = frgn_shares * close_price

                        data = {
                            "foreign_net":   frgn_net_krw,
                            "inst_net":      inst_net_krw,
                            # 개인 = -(외국인+기관) 근사 (시장 순매수 합계 ≈ 0)
                            "retail_net":    -(frgn_net_krw + inst_net_krw),
                            # 순매매량 부호로 매수비율 근사 (실제 gross buy/sell 없음)
                            "foreign_ratio": 0.65 if frgn_shares > 0 else 0.35,
                            "inst_ratio":    0.65 if inst_shares > 0 else 0.35,
                        }
                        logger.debug(
                            f"[InvestorFlow] {ticker} 네이버 수급 수집 완료 "
                            f"외국인={frgn_net_krw:+,.0f}원 기관={inst_net_krw:+,.0f}원"
                        )
                        return ticker, data

                    # 마지막 행 날짜가 조회일보다 이전이면 더 이상 탐색 불필요
                    data_rows = [r for r in rows if r.find("td")]
                    if data_rows:
                        last_cols = [td.get_text(strip=True) for td in data_rows[-1].find_all("td")]
                        if last_cols and last_cols[0] and last_cols[0] < _date_naver:
                            break

                    time.sleep(0.05)

                except Exception as _e:
                    logger.debug(f"[InvestorFlow] {ticker} {date_str} page={page} 파싱 오류: {_e}")
                    break

            logger.debug(f"[InvestorFlow] {ticker} {date_str} 수급 데이터 없음")
            return ticker, None

        # ThreadPoolExecutor로 병렬 수집 (max_workers=5: Naver 레이트리밋 방어)
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(_fetch_ticker, t): t for t in tickers}
            for future in as_completed(futures):
                try:
                    ticker, data = future.result()
                    if data is not None:
                        result[ticker] = data
                except Exception as _e:
                    logger.debug(f"[InvestorFlow] future 오류: {_e}")

        return result

    @staticmethod
    def _get_universe_tickers() -> List[str]:
        """settings + korea_universe에서 전체 KRX 유니버스 반환."""
        try:
            from src.data.loaders.korea_universe import UNIVERSE
            tickers: List[str] = []
            for sector_tickers in UNIVERSE.values():
                tickers.extend(sector_tickers)
            return list(dict.fromkeys(tickers))  # 중복 제거, 순서 유지
        except Exception:
            return []


def _business_days(start: str, end: str) -> List[str]:
    """pykrx 공식 KRX 달력으로 start~end 범위의 영업일 문자열 리스트 반환."""
    s = datetime.date.fromisoformat(start)
    e = datetime.date.fromisoformat(end)

    try:
        from pykrx import stock as _pykrx
        biz = _pykrx.get_business_days_dates(
            s.strftime("%Y%m%d"), e.strftime("%Y%m%d")
        )
        return sorted({
            (d.date() if hasattr(d, "date") else d).isoformat()
            for d in biz
        })
    except Exception:
        pass

    # Fallback: 주말만 제외 (공휴일 누락 가능)
    result = []
    cur = s
    while cur <= e:
        if cur.weekday() < 5:
            result.append(cur.isoformat())
        cur += datetime.timedelta(days=1)
    return result


# ── 스냅샷에서 종목 수급 조회 편의 함수 ────────────────────────────────────────

def get_investor_flow_for_ticker(
    date_str: str, ticker: str
) -> Optional[dict]:
    """
    스냅샷에서 특정 종목의 수급 데이터 반환.

    Returns:
        {"foreign_net": int, "inst_net": int, "retail_net": int,
         "foreign_ratio": float, "inst_ratio": float}
        또는 None (스냅샷 없음)
    """
    from src.data import snapshot_store as _ss
    flow = _ss.load_investor_flow(date_str)
    if not flow:
        return None
    return flow.get(ticker)


def get_institutional_score(date_str: str, ticker: str) -> float:
    """
    외국인+기관 동반 순매수 여부를 [0.0, 1.0] 점수로 반환.

    HunterAI·EmotionalAI에서 직접 호출 가능.

    점수 기준:
      외국인+기관 모두 순매수 → 0.8 ~ 1.0 (매수 강도 비례)
      한쪽만 순매수           → 0.5 ~ 0.7
      모두 순매도             → 0.1 ~ 0.3
      데이터 없음             → 0.5 (중립)

    Returns:
        float [0.0, 1.0]
    """
    flow = get_investor_flow_for_ticker(date_str, ticker)
    if not flow:
        return 0.5  # 데이터 없음 → 중립

    f_net = flow.get("foreign_net", 0)
    i_net = flow.get("inst_net", 0)

    f_pos = f_net > 0
    i_pos = i_net > 0

    if f_pos and i_pos:
        # 외국인+기관 모두 순매수: 매수 강도 기반 0.8~1.0
        total_buy = abs(f_net) + abs(i_net)
        # 100억(1e10) 이상 동반 순매수 → 1.0
        strength = min(1.0, total_buy / 1e10)
        return round(0.80 + strength * 0.20, 4)
    elif f_pos or i_pos:
        # 한쪽만: 0.55~0.70
        net = abs(f_net if f_pos else i_net)
        strength = min(1.0, net / 5e9)
        return round(0.55 + strength * 0.15, 4)
    else:
        # 모두 순매도: 0.10~0.40
        total_sell = abs(f_net) + abs(i_net)
        strength = min(1.0, total_sell / 1e10)
        return round(0.40 - strength * 0.30, 4)


# ── 모듈 레벨 싱글톤 ────────────────────────────────────────────────────────────

investor_flow_loader = InvestorFlowLoader()
