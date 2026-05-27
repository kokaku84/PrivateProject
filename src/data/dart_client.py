"""
DART (금융감독원 전자공시) OpenAPI 클라이언트.

fnlttSinglAcntAll (전체 재무제표) → ROE, 부채비율, 유동비율, 순이익률, 매출증가율 계산.
KRX 6자리 ticker → DART corp_code 매핑은 corpCode.xml 벌크 다운로드로 구축.

캐시:
    data/cache/fundamental/dart_corp_codes.json  — ticker→corp_code 매핑 (일 1회 갱신)

환경변수:
    OPENAPI_DART_API_KEY — opendart.fss.or.kr 에서 무료 발급

사용:
    from src.data.dart_client import DARTClient
    client = DARTClient()
    result = client.fetch_all('005930', 2023)
    # {'roe': 4.3, 'debt_equity': 25.4, 'current_ratio': 258.8,
    #  'net_profit_margin': 6.0, 'revenue_growth_yoy': -14.9}
"""
from __future__ import annotations

import io
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path
from typing import Dict, Optional

from src.config import settings

logger = logging.getLogger("TradingEngine")

# ── 상수 ────────────────────────────────────────────────────────────────────
_BASE_URL    = "https://opendart.fss.or.kr/api"
_MIN_INTERVAL = 0.2          # 초 (DART 20,000 req/day 제한 여유 있음)
_CORP_CODE_CACHE = (
    Path(__file__).parent.parent.parent / "data" / "snapshots" / "fundamental"
    / "dart_corp_codes.json"
)

# 사업보고서 코드 (연간)
_ANNUAL_REPORT_CODE = "11011"

# 보고서 종류별 포함 월수 (흐름 지표 연환산에 사용)
_REPORT_MONTHS: dict[str, int] = {
    "11011": 12,  # 사업보고서 (연간)
    "11012": 6,   # 반기보고서
    "11013": 3,   # 1분기 보고서
    "11014": 9,   # 3분기 보고서
}

# BS / IS 에서 추출할 account_id → 내부 키 매핑
_BS_ACCOUNTS: dict[str, str] = {
    "ifrs-full_Equity":              "equity",
    "ifrs-full_Liabilities":         "liabilities",
    "ifrs-full_CurrentAssets":       "current_assets",
    "ifrs-full_CurrentLiabilities":  "current_liabilities",
    "ifrs-full_Assets":              "total_assets",   # 총자산 — ROA 계산용
}
_IS_ACCOUNTS: dict[str, str] = {
    "ifrs-full_ProfitLoss":                   "net_income",
    "ifrs-full_Revenue":                      "revenue",
    "dart_Revenue":                           "revenue",           # 일부 기업 대체 account_id
    "ifrs-full_BasicEarningsLossPerShare":    "eps",               # 기본주당순이익(손실) KRW
    "ifrs-full_DilutedEarningsLossPerShare":  "eps_diluted",       # 희석주당순이익
    "dart_OperatingIncomeLoss":               "operating_income",  # 영업이익(손실)
}
# IS 없이 CIS만 있는 기업 (예: SK하이닉스) — CIS에서 동일 account_id 사용
_IS_DIV = frozenset({"IS", "CIS"})

# CF (현금흐름표) — 영업활동 현금흐름 (Operating Cash Flow)
_CF_ACCOUNTS: dict[str, str] = {
    "ifrs-full_CashFlowsFromUsedInOperatingActivities":    "cfo",
    "ifrs-full_NetCashFlowsFromOperatingActivities":       "cfo",  # 일부 기업 대체
    "dart_CashFlowsFromOperatingActivities":               "cfo",  # DART 자체 account_id
}

# 데이터 없을 때 반환하는 중립값
NEUTRAL_FUNDAMENTALS: dict = {
    "roe":                None,
    "debt_equity":        None,
    "current_ratio":      None,
    "net_profit_margin":  None,
    "revenue_growth_yoy": None,
}


# ── 유틸 ─────────────────────────────────────────────────────────────────────

def _parse_amount(raw: str) -> Optional[float]:
    """금액 문자열 → float. 빈 문자열·비숫자 → None."""
    if not raw:
        return None
    cleaned = raw.replace(",", "").replace(" ", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


# ── 클라이언트 ───────────────────────────────────────────────────────────────

class DARTClient:
    """DART OpenAPI REST 클라이언트.

    * corp_code 매핑을 한 번 다운로드하고 파일 캐시.
    * fetch_all(ticker, year) → 5개 재무비율 dict (실패 시 빈 dict).
    * 인터페이스는 구 KRXOpenAPIClient.fetch_all()과 동일하게 유지.
    """

    def __init__(self) -> None:
        self._api_key: str = getattr(settings, "DART_API_KEY", "")
        self._last_call: float = 0.0
        self._corp_map: Dict[str, str] = {}   # ticker(6자리) → corp_code(8자리)
        self._corp_map_loaded: bool = False

    # ── corp_code 매핑 ────────────────────────────────────────────────────

    def _ensure_corp_map(self) -> None:
        """corp_code 매핑이 로드됐는지 확인. 없으면 DART에서 다운로드."""
        if self._corp_map_loaded:
            return

        # 파일 캐시 확인 (오늘 날짜면 그대로 사용)
        if _CORP_CODE_CACHE.exists():
            try:
                meta = json.loads(_CORP_CODE_CACHE.read_text(encoding="utf-8"))
                if meta.get("date") == str(date.today()):
                    self._corp_map = meta["map"]
                    self._corp_map_loaded = True
                    logger.debug(
                        f"[DART] corp_code 캐시 로드 — {len(self._corp_map)}개"
                    )
                    return
            except Exception:
                pass

        # DART corpCode.xml 벌크 다운로드
        self._corp_map = self._download_corp_codes()
        self._corp_map_loaded = True

        if self._corp_map:
            _CORP_CODE_CACHE.parent.mkdir(parents=True, exist_ok=True)
            try:
                _CORP_CODE_CACHE.write_text(
                    json.dumps(
                        {"date": str(date.today()), "map": self._corp_map},
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                logger.info(
                    f"[DART] corp_code 캐시 저장 — {len(self._corp_map)}개 종목"
                )
            except Exception as e:
                logger.debug(f"[DART] corp_code 캐시 저장 실패: {e}")

    def _download_corp_codes(self) -> Dict[str, str]:
        """DART corpCode.xml zip 다운로드 → {stock_code: corp_code} dict."""
        if not self._api_key:
            logger.debug("[DART] API 키 없음 — corp_code 다운로드 스킵")
            return {}

        url = f"{_BASE_URL}/corpCode.xml?crtfc_key={self._api_key}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()

            zf = zipfile.ZipFile(io.BytesIO(raw))
            xml_bytes = zf.read("CORPCODE.xml")
            root = ET.fromstring(xml_bytes.decode("utf-8"))

            mapping: Dict[str, str] = {}
            for item in root.findall("list"):
                stock_code = (item.findtext("stock_code") or "").strip()
                corp_code  = (item.findtext("corp_code")  or "").strip()
                if stock_code and corp_code:
                    mapping[stock_code] = corp_code

            logger.info(f"[DART] corpCode.xml 다운로드 완료 — {len(mapping)}개 상장사")
            return mapping

        except Exception as e:
            logger.warning(f"[DART] corpCode.xml 다운로드 실패: {e}")
            return {}

    def get_corp_code(self, ticker: str) -> Optional[str]:
        """KRX 6자리 ticker → DART 8자리 corp_code. 없으면 None."""
        self._ensure_corp_map()
        return self._corp_map.get(ticker)

    # ── HTTP ─────────────────────────────────────────────────────────────────

    def _get(self, endpoint: str, params: dict, retries: int = 3) -> Optional[dict]:
        """GET 요청. 지수 백오프 재시도. 실패 시 None."""
        if not self._api_key:
            return None

        elapsed = time.time() - self._last_call
        if elapsed < _MIN_INTERVAL:
            time.sleep(_MIN_INTERVAL - elapsed)

        params["crtfc_key"] = self._api_key
        url = f"{_BASE_URL}/{endpoint}?{urllib.parse.urlencode(params)}"

        for attempt in range(retries):
            try:
                self._last_call = time.time()
                req = urllib.request.Request(
                    url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

                status = data.get("status", "")
                if status == "000":
                    return data
                # 013 = 조회 데이터 없음 (정상적 빈 결과)
                if status == "013":
                    logger.debug(
                        f"[DART] {endpoint} — 데이터 없음 (status=013)"
                    )
                    return None
                logger.debug(
                    f"[DART] {endpoint} 오류 status={status}: {data.get('message')}"
                )
                return None

            except urllib.error.HTTPError as e:
                if e.code in (429, 503):
                    wait = 5.0 * (attempt + 1)
                    time.sleep(wait)
                else:
                    logger.debug(f"[DART] HTTP {e.code}: {endpoint}")
                    return None
            except Exception as e:
                logger.debug(f"[DART] 요청 실패 ({endpoint}): {e}")
                if attempt < retries - 1:
                    time.sleep(1.0 * (attempt + 1))

        return None

    # ── 재무 데이터 파싱 ──────────────────────────────────────────────────────

    @staticmethod
    def _parse_financials(items: list, months: int = 12) -> dict:
        """재무제표 항목 리스트 → 재무비율 계산.

        Args:
            items:  DART fnlttSinglAcntAll.json list 항목
            months: 보고서 포함 월수 (연간=12, 반기=6, 1분기=3, 3분기=9).
                    ROE/ROA/EPS 연환산에 사용. NPM/영업이익률/매출증가율은
                    분모·분자 모두 같은 기간이므로 연환산 불필요.
        """
        vals: dict = {}

        for item in items:
            account_id = item.get("account_id", "")
            sj_div     = item.get("sj_div", "")

            # BS 항목
            if sj_div == "BS" and account_id in _BS_ACCOUNTS:
                key = _BS_ACCOUNTS[account_id]
                current = _parse_amount(item.get("thstrm_amount", ""))
                prior   = _parse_amount(item.get("frmtrm_amount", ""))
                if current is not None:
                    vals[key] = current
                if prior is not None:
                    vals[f"{key}_prev"] = prior

            # IS/CIS 항목 (중복 방지: IS 우선, 없으면 CIS 사용)
            elif sj_div in _IS_DIV and account_id in _IS_ACCOUNTS:
                key = _IS_ACCOUNTS[account_id]
                if key not in vals:
                    current = _parse_amount(item.get("thstrm_amount", ""))
                    prior   = _parse_amount(item.get("frmtrm_amount", ""))
                    if current is not None:
                        vals[key] = current
                    if prior is not None:
                        vals[f"{key}_prev"] = prior

            # CF (현금흐름표) — 영업활동 현금흐름 (중복 방지: 첫 번째 값 사용)
            elif sj_div == "CF" and account_id in _CF_ACCOUNTS:
                key = _CF_ACCOUNTS[account_id]
                if key not in vals:
                    current = _parse_amount(item.get("thstrm_amount", ""))
                    if current is not None:
                        vals[key] = current

        result: dict = {}

        # 손익계산서 원시값 (비율 계산용)
        net_income_raw    = vals.get("net_income")
        equity            = vals.get("equity")
        equity_prev       = vals.get("equity_prev")
        liabilities       = vals.get("liabilities")
        current_assets    = vals.get("current_assets")
        current_liab      = vals.get("current_liabilities")
        revenue           = vals.get("revenue")
        revenue_prev      = vals.get("revenue_prev")
        eps_raw           = vals.get("eps")
        total_assets      = vals.get("total_assets")
        total_assets_prev = vals.get("total_assets_prev")
        operating_income  = vals.get("operating_income")
        cfo_raw           = vals.get("cfo")

        # 분기·반기 보고서: 흐름 지표 연환산 계수
        annualize = 12.0 / months if months and months > 0 else 1.0
        net_income_ann = (
            net_income_raw * annualize if net_income_raw is not None else None
        )

        # ROE = 연환산순이익 / 평균자본총계 × 100
        if net_income_ann is not None and equity:
            avg_equity = (equity + equity_prev) / 2 if equity_prev else equity
            if avg_equity != 0:
                result["roe"] = round(net_income_ann / avg_equity * 100, 2)

        # 부채비율 = 부채총계 / 자본총계 × 100  (BS 시점 지표 — 연환산 불필요)
        if liabilities is not None and equity:
            if equity != 0:
                result["debt_equity"] = round(liabilities / equity * 100, 2)

        # 유동비율 = 유동자산 / 유동부채 × 100  (BS 시점 지표)
        if current_assets is not None and current_liab:
            if current_liab != 0:
                result["current_ratio"] = round(current_assets / current_liab * 100, 2)

        # 순이익률 = 순이익 / 매출 × 100  (같은 기간 비율 — 연환산 불필요)
        if net_income_raw is not None and revenue:
            if revenue != 0:
                result["net_profit_margin"] = round(net_income_raw / revenue * 100, 2)

        # 매출증가율 = (당기 - 전기동기) / 전기동기 × 100  (YoY 비율 — 연환산 불필요)
        if revenue is not None and revenue_prev:
            if revenue_prev != 0:
                result["revenue_growth_yoy"] = round(
                    (revenue - revenue_prev) / revenue_prev * 100, 2
                )

        # EPS (주당순이익) — 연환산: 연간 PER 계산에 사용
        if eps_raw is not None:
            result["eps"] = round(eps_raw * annualize, 2)

        # BPS (주당순자산) = 자본총계 / 발행주식수
        # 발행주식수 = 원시순이익 / 원시EPS (기간 무관하게 비율이 일정 → 연환산 불필요)
        if equity is not None and eps_raw and eps_raw != 0 and net_income_raw and net_income_raw != 0:
            shares = abs(net_income_raw / eps_raw)   # abs: 손실기업 음수 EPS 처리
            if shares > 0:
                result["bps"] = round(equity / shares, 2)

        # ROA (총자산이익률) = 연환산순이익 / 평균총자산 × 100
        if net_income_ann is not None and total_assets and total_assets != 0:
            avg_assets = (
                (total_assets + total_assets_prev) / 2
                if total_assets_prev else total_assets
            )
            result["roa"] = round(net_income_ann / avg_assets * 100, 2)

        # 영업이익률 = 영업이익 / 매출 × 100  (같은 기간 비율 — 연환산 불필요)
        if operating_income is not None and revenue and revenue != 0:
            result["operating_margin"] = round(operating_income / revenue * 100, 2)

        # 매출액 (원시값, 억원 단위) — 분기 cross-cache YoY 계산에 사용
        # 분기 보고서의 revenue는 당기 누적액 (Q1=1분기, H1=반기, Q3=3분기)
        # 연환산하지 않음 — 전기동기 대비 비율이므로 기간이 같아야 의미 있음
        if revenue is not None:
            result["revenue"] = round(revenue / 1e8, 4)   # 원 → 억원

        # 영업활동 현금흐름률 = CFO / 매출 × 100  (현금창출력 품질 지표)
        # 연환산: 분기 CFO를 연간 기준으로 환산 (동일 기간 비율이 아니므로 연환산 필요)
        if cfo_raw is not None and revenue and revenue != 0:
            cfo_ann = cfo_raw * annualize
            result["cfo_margin"] = round(cfo_ann / revenue * 100, 2)

        return result

    # ── Public API ───────────────────────────────────────────────────────────

    def fetch_all(
        self,
        ticker: str,
        year: int,
        reprt_code: str = _ANNUAL_REPORT_CODE,
    ) -> dict:
        """KRX 6자리 ticker + 연도 + 보고서코드 → 재무비율 dict.

        Args:
            ticker:      KRX 6자리 종목코드
            year:        사업연도 (YYYY)
            reprt_code:  "11011"=연간, "11012"=반기, "11013"=1분기, "11014"=3분기

        Returns:
            재무비율 dict. 실패 시 빈 dict {}.
        """
        corp_code = self.get_corp_code(ticker)
        if not corp_code:
            logger.debug(f"[DART] {ticker} — corp_code 없음 (비상장 또는 ETF)")
            return {}

        months = _REPORT_MONTHS.get(reprt_code, 12)

        data = self._get(
            "fnlttSinglAcntAll.json",
            params={
                "corp_code":  corp_code,
                "bsns_year":  str(year),
                "reprt_code": reprt_code,
                "fs_div":     "CFS",   # 연결재무제표 (없으면 개별로 재시도)
            },
        )

        # 연결재무제표 없으면 개별재무제표(OFS) 시도
        if data is None:
            data = self._get(
                "fnlttSinglAcntAll.json",
                params={
                    "corp_code":  corp_code,
                    "bsns_year":  str(year),
                    "reprt_code": reprt_code,
                    "fs_div":     "OFS",
                },
            )

        if data is None or not data.get("list"):
            logger.debug(f"[DART] {ticker}({corp_code}) {year}년 reprt={reprt_code} 데이터 없음")
            return {}

        ratios = self._parse_financials(data["list"], months=months)
        if ratios:
            logger.debug(
                f"[DART] {ticker} {year}(reprt={reprt_code}): "
                f"ROE={ratios.get('roe')}, D/E={ratios.get('debt_equity')}, "
                f"CR={ratios.get('current_ratio')}, NPM={ratios.get('net_profit_margin')}, "
                f"RevGr={ratios.get('revenue_growth_yoy')}, "
                f"Rev(억)={ratios.get('revenue')}, CFOm={ratios.get('cfo_margin')}"
            )
        return ratios
