"""
DailyOutputDir — KST 날짜 기반 출력 경로 싱글톤.

프로젝트 산출물 저장 규칙 (CLAUDE.md 와 동일):
  log/YYYYMMDD/{subdir}/  ← 날짜별 프로그램 실행 로그/리포트/스크립트
  data/                   ← 영구 데이터 (snapshots, cache, DB, bad_tickers 등)
  temp/                   ← 개발 중 임시 파일 (커밋 금지)
  plans/                  ← 개발 계획 문서

사용:
    from src.utils.output_dir import DailyOutputDir

    DailyOutputDir.init()                         # main.py 최상단에서 1회 호출
    script_dir  = DailyOutputDir.get("script")    # → log/20260331/script/
    raw_dir     = DailyOutputDir.get("raw")       # → log/20260331/raw/
    drama_dir   = DailyOutputDir.get("drama")     # → log/20260331/drama/
    trades_dir  = DailyOutputDir.get("trades")    # → log/20260331/trades/
    risk_dir    = DailyOutputDir.get("risk")      # → log/20260331/risk/
    ctx_dir     = DailyOutputDir.get("context")   # → log/20260331/context/
    bt_dir      = DailyOutputDir.get("backtest")  # → log/20260331/backtest/

    # 서브디렉토리 없이 날짜 폴더 직접 접근
    root        = DailyOutputDir.root()           # → log/20260331/
"""
from __future__ import annotations

import datetime
from pathlib import Path

# KST = UTC+9
_KST_OFFSET = datetime.timezone(datetime.timedelta(hours=9))


class DailyOutputDir:
    _date: str  = ""
    _base: Path = Path("log")   # 날짜별 산출물은 log/ 하위에 저장

    @classmethod
    def init(cls, base: Path | None = None, date: str | None = None) -> None:
        """
        초기화. main.py 최상단에서 한 번만 호출한다.

        Args:
            base : 루트 디렉토리 (기본값 "log")
            date : 날짜 문자열 YYYYMMDD (기본값: 현재 KST 날짜)
        """
        if base is not None:
            cls._base = Path(base)
        cls._date = date or datetime.datetime.now(_KST_OFFSET).strftime("%Y%m%d")

    @classmethod
    def get(cls, subdir: str) -> Path:
        """
        log/YYYYMMDD/{subdir}/ 경로를 반환한다. 디렉토리는 자동 생성.

        init() 없이 호출되면 현재 KST 날짜로 자동 초기화한다.
        """
        if not cls._date:
            cls._date = datetime.datetime.now(_KST_OFFSET).strftime("%Y%m%d")
        path = cls._base / cls._date / subdir
        path.mkdir(parents=True, exist_ok=True)
        return path

    @classmethod
    def root(cls) -> Path:
        """
        log/YYYYMMDD/ 날짜 루트 경로를 반환한다. 디렉토리는 자동 생성.
        """
        if not cls._date:
            cls._date = datetime.datetime.now(_KST_OFFSET).strftime("%Y%m%d")
        path = cls._base / cls._date
        path.mkdir(parents=True, exist_ok=True)
        return path

    @classmethod
    def path(cls, subdir: str) -> Path:
        """
        log/YYYYMMDD/{subdir}/ 경로만 반환. 디렉토리 생성 없음.

        get() 대신 lazy 생성이 필요한 컴포넌트(DramaBroadcaster 등)에서 사용.
        실제 쓰기 직전에 mkdir을 호출하는 것이 호출자의 책임.
        """
        if not cls._date:
            cls._date = datetime.datetime.now(_KST_OFFSET).strftime("%Y%m%d")
        return cls._base / cls._date / subdir

    @classmethod
    def today(cls) -> str:
        """현재 설정된 날짜 문자열 YYYYMMDD 반환."""
        if not cls._date:
            cls._date = datetime.datetime.now(_KST_OFFSET).strftime("%Y%m%d")
        return cls._date
