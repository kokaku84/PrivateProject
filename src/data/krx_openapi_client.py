"""
KRX OpenAPI 클라이언트 (openapi.krx.co.kr).

ROE, 부채비율(D/E), 유동비율, 순이익률, 매출증가율을 조회한다.
OPENAPI_KRX_API_KEY 환경변수로 인증.

⚠️  엔드포인트 검증 필요:
    실제 URL/파라미터는 openapi.krx.co.kr 개발자 포털에서 확인.
    DEBUG_RAW_RESPONSE=True 시 첫 호출의 raw JSON을 로깅하여 스키마 검증.

사용:
    from src.data.krx_openapi_client import KRXOpenAPIClient
    client = KRXOpenAPIClient()
    result = client.fetch_all('005930', 2025)
    # {'roe': 18.5, 'debt_equity': 35.2, 'current_ratio': 220.0, ...}
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional

from src.config import settings

logger = logging.getLogger("TradingEngine")

# ── 상수 ──────────────────────────────────────────────────────────────────────
_BASE_URL = "https://openapi.krx.co.kr/contents"   # ⚠️ 실제 URL 검증 필요
_MIN_INTERVAL = 0.6          # 최소 요청 간격 초 (≈100 req/min 제한 준수)
DEBUG_RAW_RESPONSE = True    # True = 첫 호출 시 raw JSON 로깅 (스키마 검증)

# 데이터 없을 때 반환하는 중립값 (None = 미수집, 0이 아님)
NEUTRAL_FUNDAMENTALS: dict = {
    "roe":                None,
    "debt_equity":        None,
    "current_ratio":      None,
    "net_profit_margin":  None,
    "revenue_growth_yoy": None,
}


class KRXOpenAPIClient:
    """KRX OpenAPI REST 클라이언트.

    인스턴스당 마지막 호출 시각을 추적해 MIN_INTERVAL 레이트리밋 적용.
    네트워크 실패 시 NEUTRAL_FUNDAMENTALS 반환 — 전략은 None=중립으로 처리.
    """

    def __init__(self) -> None:
        self._api_key: str = getattr(settings, "KRX_OPENAPI_KEY", "")
        self._last_call: float = 0.0
        self._debug_logged: set = set()   # 이미 로깅한 엔드포인트 추적

    # ── Low-level HTTP ────────────────────────────────────────────────────────

    def _get(self, endpoint: str, params: dict, retries: int = 3) -> Optional[dict]:
        """GET 요청. 지수 백오프 재시도. 실패 시 None 반환."""
        if not self._api_key:
            logger.debug("[KRXOpenAPI] API 키 없음 — 스킵")
            return None

        # 레이트리밋
        elapsed = time.time() - self._last_call
        if elapsed < _MIN_INTERVAL:
            time.sleep(_MIN_INTERVAL - elapsed)

        params["AUTH_KEY"] = self._api_key   # ⚠️ 파라미터명 검증 필요
        url = f"{_BASE_URL}/{endpoint}?{urllib.parse.urlencode(params)}"

        for attempt in range(retries):
            try:
                self._last_call = time.time()
                req = urllib.request.Request(
                    url,
                    headers={"Accept": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    raw = resp.read().decode("utf-8")
                    data = json.loads(raw)

                    # 스키마 디버깅 (엔드포인트당 최초 1회)
                    if DEBUG_RAW_RESPONSE and endpoint not in self._debug_logged:
                        logger.info(
                            f"[KRXOpenAPI] DEBUG raw ({endpoint}): "
                            f"{raw[:500]}"
                        )
                        self._debug_logged.add(endpoint)

                    return data

            except urllib.error.HTTPError as e:
                if e.code in (429, 503):
                    wait = 5.0 * (attempt + 1)
                    logger.debug(f"[KRXOpenAPI] {e.code} — {wait:.0f}초 대기 후 재시도")
                    time.sleep(wait)
                else:
                    logger.debug(f"[KRXOpenAPI] HTTP {e.code}: {endpoint}")
                    return None
            except Exception as e:
                logger.debug(f"[KRXOpenAPI] 요청 실패 ({endpoint}): {e}")
                if attempt < retries - 1:
                    time.sleep(1.0 * (attempt + 1))

        return None

    # ── 엔드포인트별 조회 ─────────────────────────────────────────────────────

    def fetch_financial_ratios(self, ticker: str, year: int) -> dict:
        """ROE, D/E, 유동비율 조회.

        ⚠️ 엔드포인트 경로 및 파라미터명은 openapi.krx.co.kr 포털에서 검증 필요.
        현재는 스텁 — DEBUG_RAW_RESPONSE=True 로 raw JSON 확인 후 파싱 로직 완성.
        """
        # ⚠️ 실제 endpoint / 파라미터 검증 필요
        raw = self._get(
            endpoint="COM/GenerateOTP.jspx",   # placeholder
            params={
                "bld":    "dbms/MDC/STAT/standard/MDCSTAT03101",
                "ticker": ticker,
                "year":   str(year),
            },
        )
        if raw is None:
            return {}

        # ⚠️ 아래 파싱 로직은 raw JSON 스키마 확인 후 완성
        try:
            return {
                "roe":           float(raw.get("ROE",           0) or 0) or None,
                "debt_equity":   float(raw.get("DEBT_EQUITY",   0) or 0) or None,
                "current_ratio": float(raw.get("CURRENT_RATIO", 0) or 0) or None,
            }
        except Exception:
            return {}

    def fetch_income_statement(self, ticker: str, year: int) -> dict:
        """순이익률, 매출증가율 조회.

        ⚠️ 엔드포인트 및 파라미터 검증 필요.
        """
        raw = self._get(
            endpoint="COM/GenerateOTP.jspx",   # placeholder
            params={
                "bld":    "dbms/MDC/STAT/standard/MDCSTAT03201",
                "ticker": ticker,
                "year":   str(year),
            },
        )
        if raw is None:
            return {}

        try:
            return {
                "net_profit_margin":  float(raw.get("NET_PROFIT_MARGIN",  0) or 0) or None,
                "revenue_growth_yoy": float(raw.get("REVENUE_GROWTH_YOY", 0) or 0) or None,
            }
        except Exception:
            return {}

    # ── Public API ────────────────────────────────────────────────────────────

    def fetch_all(self, ticker: str, year: int) -> dict:
        """전체 재무지표 병합 조회.

        부분 실패 허용 — 성공한 필드만 반환, 나머지는 NEUTRAL_FUNDAMENTALS 값.
        실패 필드는 None (미수집 sentinel, 전략에서 중립으로 처리).
        """
        result = dict(NEUTRAL_FUNDAMENTALS)

        ratios = self.fetch_financial_ratios(ticker, year)
        result.update({k: v for k, v in ratios.items() if v is not None})

        income = self.fetch_income_statement(ticker, year)
        result.update({k: v for k, v in income.items() if v is not None})

        # 모든 필드가 None이면 빈 dict 반환 (캐시에 저장하지 않음)
        if all(v is None for v in result.values()):
            return {}

        return result
