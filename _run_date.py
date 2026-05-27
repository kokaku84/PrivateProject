"""
백테스트 날짜 지정 실행기.

사용법:
  py _run_date.py 2026-03-30
  py _run_date.py          # 날짜 미지정 → today (라이브 실행과 동일)

작동 방식:
  1. BACKTEST_DATE 환경변수 설정 → settings.BACKTEST_DATE 로드
  2. datetime.date.today() 도 해당 날짜로 patch (DB 멱등성 체크용)
  3. main.py 와 동일한 부팅 순서로 실행
"""
import os
import sys
import datetime
from unittest.mock import patch

# ── 날짜 결정 ─────────────────────────────────────────────────────────────────
if len(sys.argv) >= 2:
    _date_arg = sys.argv[1].strip()
    try:
        TARGET_DATE = datetime.date.fromisoformat(_date_arg)
    except ValueError:
        print(f"[ERROR] 날짜 형식 오류: {_date_arg!r} — YYYY-MM-DD 형식 사용")
        sys.exit(1)
else:
    TARGET_DATE = datetime.date.today()

# ── KRX 거래일 판정 (Holiday Detector) ───────────────────────────────────────
def is_trading_day(target_date: datetime.date) -> bool:
    """
    KRX 거래일 여부 판정 — 3단계 (빠른 것 우선):

    0단계 (즉시): 주말 → False
    1단계 (디스크, 0ms): OHLCV 스냅샷 + 대형주 3개(005930·000660·035420) 데이터 검증
                         → 2개 이상 해당 날짜 데이터 확인 시 거래일 확정
                         → 스냅샷은 있지만 날짜 데이터 없음(대체공휴일 등) → 2단계 진행
    2단계 (네트워크): pykrx get_business_days_dates — 공식 KRX 달력
    3단계 (fallback): yfinance 삼성전자 프로빙
    """
    if target_date.weekday() >= 5:
        return False

    # 1단계: OHLCV 스냅샷 존재 확인 + 대형주 3개 데이터 검증 (네트워크 없이 0ms)
    # 스냅샷이 있어도 대형주 3개가 해당 날짜 데이터를 포함해야 거래일 확정.
    # 대체공휴일(예: 2026-03-02 삼일절 대체) 시 스냅샷 폴더는 존재하지만
    # 마지막 데이터가 전거래일(T-1)에 머물러 있어 target_date 키가 없음.
    try:
        from pathlib import Path
        import json as _json
        _snap_dir = Path("data/snapshots/ohlcv") / target_date.isoformat()
        _target_str = target_date.isoformat()
        if _snap_dir.exists() and any(_snap_dir.iterdir()):
            # 대형주 3개(삼성전자·SK하이닉스·NAVER)가 해당 날짜 데이터를 포함하는지 확인
            _probe_tickers = ["005930", "000660", "035420"]
            _confirmed = 0
            for _t in _probe_tickers:
                _f = _snap_dir / f"{_t}.json"
                if _f.exists():
                    try:
                        _d = _json.loads(_f.read_text(encoding="utf-8"))
                        if _target_str in _d:
                            _confirmed += 1
                    except Exception:
                        pass
            if _confirmed >= 2:
                # 3개 중 2개 이상 확인 → 거래일 확정 (단일 종목 서킷브레이커·휴장 방어)
                return True
            # 스냅샷은 있지만 해당 날짜 데이터 없음 → 공휴일 가능성, pykrx로 재확인
    except Exception:
        pass

    # 2단계: pykrx 공식 달력 (네트워크)
    try:
        from pykrx import stock as _pykrx_stock
        biz_days = _pykrx_stock.get_business_days_dates(
            target_date.strftime("%Y%m%d"), target_date.strftime("%Y%m%d")
        )
        return len(biz_days) > 0
    except Exception:
        pass

    # 3단계: yfinance 삼성전자 프로빙 (fallback)
    try:
        import yfinance as _yf
        _probe = _yf.download(
            "005930.KS",
            start=target_date.isoformat(),
            end=(target_date + datetime.timedelta(days=1)).isoformat(),
            progress=False, auto_adjust=True, actions=False, timeout=15,
        )
        return not _probe.empty
    except Exception:
        return True  # 확인 불가 → 거래일로 간주


if not is_trading_day(TARGET_DATE):
    _day_name = TARGET_DATE.strftime("%A")
    print(f"[HolidayDetector] {TARGET_DATE} ({_day_name}) is a weekend/holiday. Skipping.")
    sys.exit(0)

# BACKTEST_DATE 환경변수 설정 (settings.py 가 읽는다)
os.environ["BACKTEST_DATE"] = TARGET_DATE.isoformat()
print(f"[_run_date] BACKTEST_DATE={TARGET_DATE.isoformat()}")

# patch 전에 실제 오늘 날짜를 저장 — patch 후에는 today()가 TARGET_DATE를 반환하므로
_REAL_TODAY    = datetime.date.today()
_IS_BACKTEST   = TARGET_DATE != _REAL_TODAY
# 날짜 인자를 명시적으로 넘긴 경우 → 오늘 날짜여도 리포트 생성
_HAS_DATE_ARG  = len(sys.argv) >= 2

# ── 스냅샷 자동 선수 다운로드 ────────────────────────────────────────────────
# 오늘 날짜든 과거 날짜든, OHLCV 스냅샷이 없으면 _snapshot_today.py 를 먼저 실행.
# 과거 날짜는 _batch_backtest.py 가 보통 먼저 처리하지만,
# _run_date.py 를 단독 실행할 때도 데이터를 자동으로 확보하기 위해 추가.
import subprocess as _sp
from pathlib import Path as _Path

def _snapshot_exists(date: datetime.date) -> bool:
    """OHLCV 스냅샷(일봉) 폴더에 파일이 하나라도 있으면 True"""
    _d = _Path("data/snapshots/ohlcv") / date.isoformat()
    return _d.exists() and any(_d.iterdir())

if not _snapshot_exists(TARGET_DATE):
    _mode = "오늘 날짜" if not _IS_BACKTEST else "과거 날짜"
    print(f"[AutoSnapshot] {TARGET_DATE} 스냅샷 없음 — 자동 수집 시작 ({_mode})...")
    _snap_result = _sp.run(
        [sys.executable, str(_Path(__file__).parent / "_snapshot_today.py"), TARGET_DATE.isoformat()],
        cwd=str(_Path(__file__).parent),
    )
    if _snap_result.returncode != 0:
        print(f"[AutoSnapshot] 경고: 스냅샷 수집이 오류와 함께 종료됐습니다 (code={_snap_result.returncode}). 진행합니다.")
    else:
        print(f"[AutoSnapshot] {TARGET_DATE} 스냅샷 수집 완료 — 파이프라인 기동합니다.")
else:
    print(f"[AutoSnapshot] {TARGET_DATE} snapshot exists -- skip.")

# ── datetime.date.today() patch (DB 멱등성 등 today() 직접 호출 대응) ─────────
class _FakeDate(datetime.date):
    @classmethod
    def today(cls):
        return TARGET_DATE

# ── 메인 실행 ─────────────────────────────────────────────────────────────────
with patch("datetime.date", _FakeDate):
    try:
        if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    import atexit
    import logging
    atexit.register(logging.shutdown)

    from src.utils.output_dir import DailyOutputDir
    DailyOutputDir.init()

    from dotenv import load_dotenv
    load_dotenv()

    from src.utils.logger import logger
        # _IS_BACKTEST: patch 전에 계산한 값 사용 (patch 후에는 today()가 TARGET_DATE를 반환)
    mode_tag = f"BACKTEST({TARGET_DATE.isoformat()})" if _IS_BACKTEST else "LIVE"
    logger.info(f"================ SYSTEM BOOTING [{mode_tag}] ================")

    from src.data.krx_name_cache import krx_name_cache
    krx_name_cache.build()


    # Pipeline 경로: HunterAI 포함 4-AI 파이프라인 (EmotionalAI, StatisticalAI, SwingAI, HunterAI)
    from src.engine.pipeline import Pipeline

    pipeline = Pipeline()

    # ── 백테스트 전처리: MacroLoader로 실제 미국 ETF 데이터 스냅샷 생성 ────────
    if _IS_BACKTEST:
        try:
            from src.data import snapshot_store as _ss
            # 이미 수집된 sentiment 스냅샷이 있으면 yfinance 호출 스킵 (속도 최적화)
            if _ss.load_us_sentiment(TARGET_DATE.isoformat()) is not None:
                logger.info(f"[_run_date] MacroLoader 스킵 — 기존 sentiment 스냅샷 사용 → {TARGET_DATE}")
            else:
                from src.data.macro_loader import MacroLoader
                _ml = MacroLoader()
                _extra_start = (TARGET_DATE - __import__("datetime").timedelta(days=5)).isoformat()
                _ml.load(_extra_start, TARGET_DATE.isoformat())
                _ml.save_backtest_snapshots([TARGET_DATE])
                logger.info(
                    f"[_run_date] MacroLoader QQQ/SOXX/XLK 스냅샷 저장 완료 → {TARGET_DATE}"
                )
        except Exception as _ml_exc:
            logger.warning(f"[_run_date] MacroLoader 실패 (중립값 사용): {_ml_exc}")

        # ── 백테스트 전처리: 외국인·기관 수급 스냅샷 생성 ────────────────────
        try:
            from src.data.investor_flow_loader import investor_flow_loader as _ifl
            from src.data.loaders.korea_universe import UNIVERSE as _UNI
            _all_tickers = [t for tickers in _UNI.values() for t in tickers]
            _ifl.load_for_date(TARGET_DATE.isoformat(), _all_tickers)
            logger.info(f"[_run_date] InvestorFlow 수급 스냅샷 준비 완료 → {TARGET_DATE}")
        except Exception as _ifl_exc:
            logger.warning(f"[_run_date] InvestorFlow 수집 실패 (중립 사용): {_ifl_exc}")

    session_results = pipeline.run_trading_day()

    # ── 백테스트 상세 리포트 생성 ─────────────────────────────────────────────
    # _HAS_DATE_ARG: 날짜 인자 명시 시 항상 생성 (오늘 날짜여도 포함)
    # _IS_BACKTEST(과거 날짜)만으로는 오늘 날짜 단독 실행 시 리포트가 생성되지 않음
    if _HAS_DATE_ARG and session_results:
        try:
            from src.engine.backtest_report_writer import backtest_report_writer
            report_path = backtest_report_writer.write(
                session_results  = session_results,
                portfolios       = pipeline._portfolios,
                global_ctx       = pipeline._global_ctx,
                market_data      = pipeline._market_data,
                backtest_date    = TARGET_DATE,
            )
            logger.info(f"[_run_date] 상세 리포트 → {report_path}")
        except Exception as _rw_exc:
            logger.warning(f"[_run_date] 리포트 작성 실패: {_rw_exc}")
