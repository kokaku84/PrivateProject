"""
KRX 펀더멘털 데이터 캐시.

[일별 스냅샷 — pykrx]  data/snapshots/fundamental/{YYYY-MM-DD}/fundamental_{YYYY-MM-DD}.json
  필드: per, pbr, eps, bps, dividend_yield
  pykrx get_market_fundamental(date) 로 전 종목 1회 조회.

[연간 캐시 — DART OpenAPI]  data/snapshots/fundamental/annual/annual_{YYYY}.json
  필드: roe, debt_equity, current_ratio, net_profit_margin, revenue_growth_yoy
  분기 재무제표 기반 — 매일 변하지 않으므로 연간 1회 조회.

두 소스를 병합한 9개 필드 통합 dict 반환.
실패 시 빈 dict → 전략에서 None=중립 fallback.

사용법:
    from src.data.fundamental_cache import (
        load_fundamentals, fundamental_score, extended_fundamental_score, is_quality_stock
    )
    fund = load_fundamentals('2026-03-04')
    f    = fund.get('005930', {})
    print(f['per'], f['dividend_yield'], f.get('roe'))
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger("TradingEngine")

_SNAPSHOT_ROOT = Path(__file__).parent.parent.parent / "data" / "snapshots" / "fundamental"
_ANNUAL_ROOT   = _SNAPSHOT_ROOT / "annual"

# 일별 캐시에 반드시 있어야 하는 pykrx 필드 (구형 캐시 감지용)
_PYKRX_REQUIRED_FIELDS = {"per", "pbr", "eps", "bps", "dividend_yield"}


def load_fundamentals(date_str: str) -> Dict[str, dict]:
    """일별 + 연간 펀더멘털 데이터 병합 로드.

    Args:
        date_str: 'YYYY-MM-DD'

    Returns:
        {ticker: {per, pbr, eps, bps, dividend_yield,
                  roe, debt_equity, current_ratio,
                  net_profit_margin, revenue_growth_yoy}}
        각 필드는 float 또는 None (미수집).
    """
    _SNAPSHOT_ROOT.mkdir(parents=True, exist_ok=True)
    snap_file = _SNAPSHOT_ROOT / date_str / f"fundamental_{date_str}.json"

    # PIT(Point-in-Time) 연도 매핑: 사업보고서 제출 마감 3/31 → 4/1부터 사용 가능
    #   1~3월 거래 → (해당연도 - 2)년 보고서  (전전년도)
    #   4~12월 거래 → (해당연도 - 1)년 보고서  (전년도)
    _y = int(date_str[:4])
    _m = int(date_str[5:7])
    year = (_y - 2) if _m <= 3 else (_y - 1)

    # ── 일별 스냅샷 (pykrx) ───────────────────────────────────────────────────
    daily: Dict[str, dict] = {}
    if snap_file.exists():
        try:
            cached = json.loads(snap_file.read_text(encoding="utf-8"))
            # 구형 캐시(dividend_yield 없음) 감지 → 재조회
            sample = next(iter(cached.values()), {}) if cached else {}
            if _PYKRX_REQUIRED_FIELDS.issubset(sample.keys()):
                daily = cached
                logger.debug(f"[FundCache] {date_str} 일별 스냅샷 로드 — {len(daily)}종목")
            else:
                logger.debug(f"[FundCache] {date_str} 구형 스냅샷 감지 — pykrx 재조회")
        except Exception:
            pass

    if not daily:
        daily = _fetch_pykrx(date_str)
        if daily:
            try:
                snap_file.parent.mkdir(parents=True, exist_ok=True)
                snap_file.write_text(json.dumps(daily, ensure_ascii=False), encoding="utf-8")
                logger.info(f"[FundCache] {date_str} 일별 스냅샷 저장 — {len(daily)}종목")
            except Exception as e:
                logger.debug(f"[FundCache] 일별 스냅샷 저장 실패: {e}")

    # ── 연간 캐시 (KRX OpenAPI) ────────────────────────────────────────────────
    annual = _load_annual_cache(year)

    # ── 병합 ──────────────────────────────────────────────────────────────────
    if not annual:
        return daily

    merged: Dict[str, dict] = {}
    all_tickers = set(daily) | set(annual)
    for ticker in all_tickers:
        entry = dict(daily.get(ticker, {}))
        entry.update({
            k: v for k, v in annual.get(ticker, {}).items()
            if k not in entry  # 일별 필드 덮어쓰지 않음
        })
        merged[ticker] = entry

    return merged


# ── 연간 캐시 (KRX OpenAPI ROE/D/E 등) ──────────────────────────────────────

def _annual_cache_path(year: int) -> Path:
    return _ANNUAL_ROOT / f"annual_{year}.json"


def _load_annual_cache(year: int) -> Dict[str, dict]:
    """연간 캐시 로드. 없으면 KRX OpenAPI 조회 시도."""
    path = _annual_cache_path(year)
    if path.exists():
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            logger.debug(f"[FundCache] {year}년 연간 캐시 로드 — {len(data)}종목")
            return data
        except Exception:
            pass

    # DART OpenAPI 조회 시도 (키 없으면 조용히 스킵)
    return _fetch_dart(year)


def _fetch_dart(year: int) -> Dict[str, dict]:
    """DART OpenAPI로 ROE/D/E/유동비율/NPM/매출증가율 조회 후 연간 캐시 저장.

    OPENAPI_DART_API_KEY 환경변수 없으면 조용히 {} 반환.
    """
    try:
        from src.config import settings as _settings
        if not getattr(_settings, "DART_API_KEY", ""):
            return {}

        from src.data.dart_client import DARTClient
        from src.data.loaders.korea_universe import UNIVERSE

        all_tickers: list = []
        for tickers in UNIVERSE.values():
            all_tickers.extend(tickers)
        all_tickers = list(dict.fromkeys(all_tickers))

        client = DARTClient()
        result: Dict[str, dict] = {}
        fail_count = 0
        for ticker in all_tickers:
            try:
                r = client.fetch_all(ticker, year)
                if r:
                    result[ticker] = r
                    fail_count = 0
                else:
                    fail_count += 1
            except Exception:
                fail_count += 1

            # 연속 10회 실패 시 중단 (API 키 문제 가능성)
            if fail_count >= 10:
                logger.warning(f"[FundCache] DART API 연속 {fail_count}회 실패 — 수집 중단")
                break

        if result:
            path = _annual_cache_path(year)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
                logger.info(f"[FundCache] {year}년 연간 캐시 저장 (DART) — {len(result)}종목")
            except Exception as e:
                logger.debug(f"[FundCache] 연간 캐시 저장 실패: {e}")

        return result

    except ImportError:
        return {}
    except Exception as e:
        logger.debug(f"[FundCache] DART 조회 실패 ({year}): {e}")
        return {}


# ── pykrx 조회 ───────────────────────────────────────────────────────────────

def _fetch_pykrx(date_str: str) -> Dict[str, dict]:
    """pykrx get_market_fundamental 조회 — PER/PBR/EPS/BPS/DIV.

    pykrx가 data.krx.co.kr API(MDCSTAT03501)를 사용하는데, 이 API는 로그인 인증 필요.
    실패 시 Naver Finance fallback으로 폴백.
    """
    try:
        from pykrx import stock as _stock
        date_key = date_str.replace("-", "")
        df = _stock.get_market_fundamental(date_key)
        if df is None or df.empty:
            logger.debug(f"[FundCache] pykrx 빈 응답 ({date_str})")
            return _fetch_naver_fallback(date_str)

        result: Dict[str, dict] = {}
        for ticker, row in df.iterrows():
            try:
                result[str(ticker)] = {
                    "per":            float(row.get("PER", 0) or 0),
                    "pbr":            float(row.get("PBR", 0) or 0),
                    "eps":            float(row.get("EPS", 0) or 0),
                    "bps":            float(row.get("BPS", 0) or 0),
                    "dividend_yield": float(row.get("DIV", 0) or 0),  # 배당수익률 (%)
                }
            except Exception:
                pass
        logger.info(f"[FundCache] pykrx {date_str} 조회 완료 — {len(result)}종목")
        return result
    except Exception as e:
        logger.warning(f"[FundCache] pykrx 조회 실패 ({date_str}), Naver fallback 시도: {e}")
        return _fetch_naver_fallback(date_str)


def _fetch_naver_fallback(date_str: str) -> Dict[str, dict]:
    """Naver Finance에서 PER/PBR/EPS/BPS 수집 (pykrx 실패 시 fallback).

    data.krx.co.kr API는 로그인 필수이므로 Naver를 대신 사용.
    매일 호출되므로 각 일별로 수집하면 느림 → practical하지 않음.
    (주사용: load_fundamentals() → snapshot cache 사용)

    Returns:
        {ticker: {per, pbr, eps, bps, dividend_yield}}
    """
    import re
    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError:
        logger.debug(f"[FundCache] requests/bs4 미설치, Naver fallback 불가")
        return {}

    from src.data.loaders.korea_universe import UNIVERSE

    all_tickers: list[str] = []
    for tickers in UNIVERSE.values():
        all_tickers.extend(tickers)
    all_tickers = list(dict.fromkeys(all_tickers))

    _headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://finance.naver.com/",
    }

    def _parse_num(s: str) -> float:
        cleaned = re.sub(r"[^0-9.\-]", "", s.replace(",", ""))
        try:
            return float(cleaned)
        except ValueError:
            return -1.0

    result: Dict[str, dict] = {}
    for ticker in all_tickers:
        try:
            resp = requests.get(
                f"https://finance.naver.com/item/main.naver?code={ticker}",
                headers=_headers, timeout=10,
            )
            soup = BeautifulSoup(resp.text, "html.parser")

            per = pbr = eps = bps = div_yield = -1.0

            for table in soup.find_all("table"):
                rows = table.find_all("tr")
                for row in rows:
                    cells = [td.get_text(strip=True) for td in row.find_all(["th", "td"])]
                    if not cells or len(cells) < 2:
                        continue
                    label = cells[0]
                    val   = cells[1]

                    if "EPS" in label and "원" in label and eps < 0:
                        eps = _parse_num(val)
                    elif "BPS" in label and "원" in label and bps < 0:
                        bps = _parse_num(val)
                    elif label.startswith("PER") and per < 0:
                        per = _parse_num(val)
                    elif label.startswith("PBR") and pbr < 0:
                        pbr = _parse_num(val)
                    elif "배당수익률" in label and div_yield < 0 and len(cells) >= 2:
                        div_yield = _parse_num(val)

            # 배당수익률 보조 파싱
            if div_yield < 0:
                for elem in soup.find_all(["em", "span", "p", "td", "dd"]):
                    txt = elem.get_text(strip=True)
                    if "배당수익률" in txt:
                        m = re.search(r"(\d+\.\d+)\s*%", txt)
                        if m:
                            div_yield = float(m.group(1))
                            break

            result[ticker] = {
                "per":            per  if per  > 0 else -1.0,
                "pbr":            pbr  if pbr  > 0 else -1.0,
                "eps":            eps  if eps  > 0 else  0.0,
                "bps":            bps  if bps  > 0 else  0.0,
                "dividend_yield": div_yield if div_yield > 0 else 0.0,
            }

            import time
            time.sleep(0.1)  # Naver 부하 방지

        except Exception as _e:
            result[ticker] = {
                "per": -1.0, "pbr": -1.0, "eps": 0.0,
                "bps": 0.0, "dividend_yield": 0.0,
            }

    ok_count = sum(1 for v in result.values() if v["per"] > 0)
    logger.debug(f"[FundCache] Naver fallback {date_str}: {ok_count}/{len(all_tickers)}종목 PER 확보")
    return result


# ── 스코어 함수 ───────────────────────────────────────────────────────────────

def fundamental_score(per: float, pbr: float) -> float:
    """PER/PBR 기반 가치 스코어 [0.0, 1.0]. (하위 호환 유지)

    저PER + 저PBR = 높은 스코어 (가치주 우선).
    PER 또는 PBR이 0 이하(결측)이면 중립 0.5 반환.
    """
    if per <= 0 or pbr <= 0:
        return 0.5
    per_score = max(0.0, min(1.0, 1.0 - per / 30.0))
    pbr_score = max(0.0, min(1.0, 1.0 - pbr / 3.0))
    return round(0.6 * per_score + 0.4 * pbr_score, 4)


def extended_fundamental_score(fund: dict) -> float:
    """PER/PBR/ROE 복합 품질 점수 [0.0, 1.0].

    가중치: 0.40×per_score + 0.30×pbr_score + 0.30×roe_score
    None 필드 → 해당 컴포넌트만 0.5 중립 (데이터 부재로 불이익 없음).

    Args:
        fund: fundamental_data[ticker] 딕셔너리

    Returns:
        품질 점수 [0.0, 1.0]
    """
    per = fund.get("per")
    pbr = fund.get("pbr")
    roe = fund.get("roe")

    per_score = (
        max(0.0, min(1.0, 1.0 - float(per) / 30.0))
        if per and float(per) > 0 else 0.5
    )
    pbr_score = (
        max(0.0, min(1.0, 1.0 - float(pbr) / 3.0))
        if pbr and float(pbr) > 0 else 0.5
    )
    roe_score = (
        max(0.0, min(1.0, float(roe) / 20.0))  # ROE 20%+ → 만점
        if roe is not None else 0.5
    )
    return round(0.40 * per_score + 0.30 * pbr_score + 0.30 * roe_score, 4)


def is_quality_stock(fund: dict) -> bool:
    """기업 품질 게이트 — 적자·고부채 기업 탐지.

    조건 (모두 AND):
        ROE > 5.0%             (수익성)
        debt_equity < 200.0%   (재무건전성)
        net_profit_margin > 0  (흑자)

    None 필드 = 중립(통과). 데이터 부재로 유니버스 축소 금지.
    """
    roe = fund.get("roe")
    de  = fund.get("debt_equity")
    npm = fund.get("net_profit_margin")

    if roe is not None and float(roe) < 5.0:
        return False
    if de is not None and float(de) > 200.0:
        return False
    if npm is not None and float(npm) < 0.0:
        return False
    return True
