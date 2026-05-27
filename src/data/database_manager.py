"""
DatabaseManager — SQLite3 영구 포트폴리오 저장소.

AI 트레이더의 잔고·포지션·매매 이력을 DB에 기록하여
매일 엔진이 재시작될 때도 자산이 이어지도록 한다.

테이블 6개:
  wallets                  — AI별 현금 잔고 + 누적 실현손익 (최신 상태)
  positions                — AI별 보유 포지션 (ticker, 수량, 평단가) (최신 상태)
  trade_history            — 전체 매매 이력 (BUY/SELL, 사유, PnL, trade_date 포함)
  trade_pairs              — 완성된 매매 쌍 (BUY→SELL) — 기간별 수익률 통계용
                             entry_date/price/session + exit_date/price/trigger/MFE/MAE
  daily_snapshots          — 매일 첫 거래 전 지갑 상태 스냅샷 (BOD 기준)
  daily_position_snapshots — 매일 첫 거래 전 포지션 상태 스냅샷 (BOD 기준)

멱등성(Idempotency) 규칙:
  - 엔진 부팅 시 오늘 날짜의 trade_history가 이미 존재하면 → 재실행으로 판단.
  - 오늘의 trade_history + trade_pairs를 전부 삭제, BOD 스냅샷으로 롤백.
  - 오늘 첫 실행이면 → 현재 wallet/positions 상태를 BOD 스냅샷에 저장.

사용:
  from src.data.database_manager import db_manager   # 싱글톤
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional, Tuple

import os

from src.utils.logger import logger

# DB 파일 경로 — 환경변수 PORTFOLIO_DB_PATH 우선, 없으면 data/portfolio_persist.db
_DB_PATH_DEFAULT: Path = Path(__file__).resolve().parent.parent.parent / "data" / "portfolio_persist.db"
_DB_PATH: Path = Path(os.environ.get("PORTFOLIO_DB_PATH", str(_DB_PATH_DEFAULT)))

# ── ML 피처 컬럼 정의 (trade_pairs 확장) ──────────────────────────────────────
# Phase 0-A: BUY 체결 시 진입 지점 지표 스냅샷을 trade_pairs에 저장한다.
# 기존 DB는 _migrate_trade_pairs()가 ALTER TABLE ADD COLUMN으로 멱등 추가한다.
_ENTRY_COLUMNS: list = [
    # 기술 지표 (indicator_cache 기준)
    ("entry_rsi14",         "REAL NOT NULL DEFAULT -1.0"),   # RSI-14 [0,100]; -1=미기록
    ("entry_cci14",         "REAL NOT NULL DEFAULT 0.0"),    # CCI-14 [±∞]
    ("entry_atr_pct",       "REAL NOT NULL DEFAULT 0.0"),    # ATR% [0.01~0.08]
    ("entry_bb_pct",        "REAL NOT NULL DEFAULT 0.5"),    # Bollinger %B [0,1]
    ("entry_macd_hist",     "REAL NOT NULL DEFAULT 0.0"),    # MACD 히스토그램 (KRW)
    ("entry_ma20_dist",     "REAL NOT NULL DEFAULT 0.0"),    # (close-MA20)/MA20×100; cache키: ma20_dist_pct
    # 전략 시그널 (ScoreBreakdown 파생)
    ("entry_align_s",       "REAL NOT NULL DEFAULT 0.5"),    # MA 정배열 [0,1]
    ("entry_macd_s",        "REAL NOT NULL DEFAULT 0.5"),    # MACD 시그널 [0,1]
    ("entry_vol_ratio",     "REAL NOT NULL DEFAULT 1.0"),    # 거래량 배수 (today/avg10)
    ("entry_weekly_tf",     "REAL NOT NULL DEFAULT 0.5"),    # 주봉 TF 정렬 (multi_tf_alignment 평균)
    ("entry_monthly_tf",    "REAL NOT NULL DEFAULT 0.5"),    # 월봉 TF 정렬 단독 (ScoreBreakdown.monthly_tf)
    # 시장 컨텍스트
    ("entry_global_idx",    "REAL NOT NULL DEFAULT 1.0"),    # US 시장 감성 [0.8~1.2]
    ("entry_sector_s",      "REAL NOT NULL DEFAULT 0.5"),    # KR 섹터 감성 [0,1]
    ("entry_vix_proxy",     "REAL NOT NULL DEFAULT 20.0"),   # VKOSPI [15~35]
    ("entry_vix_regime",    "INTEGER NOT NULL DEFAULT 1"),   # 0=저변동<15,1=보통,2=고변동,3=극단>35
    # 수급 (investor_flow 스냅샷)
    ("entry_foreign_ratio", "REAL NOT NULL DEFAULT -1.0"),   # 외국인 매수비율 [0,1]; -1=미수집
    ("entry_inst_ratio",    "REAL NOT NULL DEFAULT -1.0"),   # 기관 매수비율 [0,1]; -1=미수집
    # 주봉 기술 지표 (WeeklyLoader / global_ctx.weekly_data)
    ("entry_weekly_rsi",    "REAL NOT NULL DEFAULT -1.0"),   # 주봉 RSI-14; -1=미기록
    ("entry_sector_rel_5d", "REAL NOT NULL DEFAULT 0.0"),    # 종목 5d수익-섹터ETF 5d수익 (%)
    # 밸류에이션 (fundamental_cache / pykrx + KRX OpenAPI)
    ("entry_per",            "REAL NOT NULL DEFAULT -1.0"),   # PER; -1=미수집
    ("entry_pbr",            "REAL NOT NULL DEFAULT -1.0"),   # PBR; -1=미수집
    ("entry_roe",            "REAL NOT NULL DEFAULT -999.0"), # ROE(%); -999=미수집
    ("entry_debt_equity",    "REAL NOT NULL DEFAULT -1.0"),   # 부채비율(%); -1=미수집
    ("entry_dividend_yield", "REAL NOT NULL DEFAULT 0.0"),    # 배당수익률(%); 0=미배당/미수집
    # DART 연간 재무비율 (dart_client.py — annual report 기반)
    ("entry_net_profit_margin",  "REAL NOT NULL DEFAULT -999.0"),  # 순이익률(%); -999=미수집
    ("entry_revenue_growth_yoy", "REAL NOT NULL DEFAULT -999.0"),  # 매출증가율(%); -999=미수집
    ("entry_roa",                "REAL NOT NULL DEFAULT -999.0"),  # 총자산이익률(%); -999=미수집
    ("entry_operating_margin",   "REAL NOT NULL DEFAULT -999.0"),  # 영업이익률(%); -999=미수집
    # DART P3 파생 피처
    ("entry_eps_turnaround",     "REAL NOT NULL DEFAULT -1.0"),    # 흑자전환 플래그; -1=미수집, 0=해당없음, 1=흑자전환
    ("entry_revenue_growth_qtr", "REAL NOT NULL DEFAULT -999.0"),  # 분기 교차캐시 매출증가율(%); -999=미수집
    ("entry_cfo_margin",         "REAL NOT NULL DEFAULT -999.0"),  # 영업현금흐름률(%); -999=미수집
    # 원시 규칙 점수
    ("entry_rule_score",    "REAL NOT NULL DEFAULT 0.0"),    # handcrafted score [0,100]
    # P5 추가 피처 (Phase 5)
    ("entry_rsi_slope5",   "REAL NOT NULL DEFAULT 0.0"),    # (RSI14 today - RSI14 5d ago) / 5
    ("entry_vol_trend",    "REAL NOT NULL DEFAULT 1.0"),    # vol_5d_avg / vol_20d_avg
    ("entry_ks_rel_str5",  "REAL NOT NULL DEFAULT 0.0"),    # ticker 5d return - market 5d return (%)
    # SwingAI 반등 타이밍 피처 (Phase 6)
    ("entry_consec_down",  "INTEGER NOT NULL DEFAULT 0"),   # 진입 직전 연속 하락일 수 [0,10]
    # 실행 품질 플래그 (② Mock 대체 종목 추적)
    ("intraday_synthetic", "INTEGER NOT NULL DEFAULT 0"),   # 1=Brownian Bridge/일봉 프록시 사용, 0=실제 장중봉
    # ⑦ 유동성 슬리피지 — 참여율 (주문금액 / 일평균거래대금 × 100)
    ("participation_pct",  "REAL NOT NULL DEFAULT 0.0"),    # 0=데이터 없음, >0=실제 참여율(%)
    # V4 추가 피처 (원탁회의 2026-05-08)
    ("entry_change_pct",         "REAL NOT NULL DEFAULT 0.0"),   # 당일 가격 변화율(%); (close-prev_close)/prev_close×100
    ("entry_upper_shadow_pct",   "REAL NOT NULL DEFAULT 0.0"),   # 윗꼬리 비율 [0,1]; (high-max(open,close))/(high-low)
    ("entry_60d_high_dist_pct",  "REAL NOT NULL DEFAULT 0.0"),   # 60일 고점 대비 거리(%); ≤0
    ("entry_candle_body_pct",    "REAL NOT NULL DEFAULT 0.0"),   # 캔들 몸통 비율 [0,1]; abs(close-open)/(high-low)
    ("entry_5d_return_pct",      "REAL NOT NULL DEFAULT 0.0"),   # 5일 수익률(%); (close/close[−5]−1)×100
    # Loop D 추가 피처 (2026-05-11)
    ("entry_stoch_k14",          "REAL NOT NULL DEFAULT 50.0"),  # Stochastic %K 14일 [0,100]; 50=중립
    ("entry_60d_low_dist_pct",   "REAL NOT NULL DEFAULT 0.0"),   # 60일 저점 대비 거리(%); ≥0
    # Phase 5-A: Macro environmental features (2026-05-15)
    # Snapshot of GlobalMarketContext env signals at BUY fill time.
    # NULL sentinels: -1.0 (level) or 0.0 (delta) for missing data.
    ("entry_vix_level",                "REAL NOT NULL DEFAULT -1.0"),    # CBOE VIX
    ("entry_vix_delta_1d",             "REAL NOT NULL DEFAULT 0.0"),     # ΔVIX vs prior day
    ("entry_usdkrw_level",             "REAL NOT NULL DEFAULT -1.0"),    # USD/KRW
    ("entry_usdkrw_delta_1d",          "REAL NOT NULL DEFAULT 0.0"),     # ΔUSDKRW (KRW)
    ("entry_us10y_level",              "REAL NOT NULL DEFAULT -1.0"),    # US 10Y yield (%)
    ("entry_us10y_delta_bp",           "REAL NOT NULL DEFAULT 0.0"),     # Δ10Y in bp
    ("entry_nvda_overnight_ret",       "REAL NOT NULL DEFAULT 0.0"),     # NVDA overnight return
    ("entry_usdjpy_delta_1d_pct",      "REAL NOT NULL DEFAULT 0.0"),     # USDJPY 1d % change
    ("entry_market_retail_intensity",  "REAL NOT NULL DEFAULT 0.0"),     # KRX universe retail/mcap
    ("entry_market_foreign_intensity", "REAL NOT NULL DEFAULT 0.0"),     # KRX universe foreign/mcap
    ("entry_fomc_impact_day",          "INTEGER NOT NULL DEFAULT 0"),    # 1=next KR day after FOMC
    # Phase 6: ML-learnable flow z-score features (Codex 2026-05-15)
    # Replace 0-fire hand-crafted filters with z-score features.
    ("entry_retail_flow_z20",          "REAL NOT NULL DEFAULT 0.0"),     # KRX retail net-buy 20d z-score
    ("entry_foreign_flow_z20",         "REAL NOT NULL DEFAULT 0.0"),     # KRX foreign net-buy 20d z-score
    ("entry_gap_reversal_z60",         "REAL NOT NULL DEFAULT 0.0"),     # -gap × intraday_reversal 60d z
    ("entry_retail_chase_pressure",    "REAL NOT NULL DEFAULT 0.0"),     # retail_z × momentum 20d z
]


class DatabaseManager:
    """
    Thread-safe SQLite3 wrapper for portfolio persistence with date-based idempotency.

    모든 쓰기 작업은 내부 Lock으로 직렬화한다.
    읽기 작업은 별도 연결(check_same_thread=False)을 사용한다.
    """

    def __init__(self, db_path: Path = _DB_PATH) -> None:
        self._path = db_path
        self._lock = threading.Lock()
        # BUY fill 시점에 저장된 ML 피처를 SELL INSERT 때까지 보관하는 임시 캐시.
        # 키: (ai_name, ticker, entry_date), 값: {컬럼명: 값}
        self._pending_features: dict = {}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        logger.info(f"[DB] 포트폴리오 DB 초기화 완료 → {self._path}")

    # ── Schema ──────────────────────────────────────────────────────────────

    def _init_schema(self) -> None:
        """테이블이 없으면 생성한다 (멱등). 기존 테이블 마이그레이션도 처리."""
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS wallets (
                    ai_name      TEXT    PRIMARY KEY,
                    cash         REAL    NOT NULL,
                    realized_pnl REAL    NOT NULL DEFAULT 0.0,
                    peak_equity  REAL    NOT NULL DEFAULT 0.0,
                    total_equity REAL    NOT NULL DEFAULT 0.0,
                    updated_at   TEXT    NOT NULL
                );

                CREATE TABLE IF NOT EXISTS positions (
                    ai_name   TEXT NOT NULL,
                    ticker    TEXT NOT NULL,
                    shares    REAL NOT NULL,
                    avg_price REAL NOT NULL,
                    PRIMARY KEY (ai_name, ticker)
                );

                CREATE TABLE IF NOT EXISTS trade_history (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    trade_date   TEXT    NOT NULL DEFAULT '',
                    trade_time   TEXT    NOT NULL DEFAULT '',
                    timestamp    TEXT    NOT NULL,
                    ai_name      TEXT    NOT NULL,
                    ticker       TEXT    NOT NULL,
                    action       TEXT    NOT NULL,
                    price        REAL    NOT NULL,
                    shares       REAL    NOT NULL,
                    realized_pnl REAL    NOT NULL DEFAULT 0.0,
                    reason       TEXT,
                    session      TEXT
                );

                CREATE TABLE IF NOT EXISTS daily_snapshots (
                    snapshot_date TEXT NOT NULL,
                    ai_name       TEXT NOT NULL,
                    cash          REAL NOT NULL,
                    realized_pnl  REAL NOT NULL DEFAULT 0.0,
                    peak_equity   REAL NOT NULL DEFAULT 0.0,
                    PRIMARY KEY (snapshot_date, ai_name)
                );

                CREATE TABLE IF NOT EXISTS daily_position_snapshots (
                    snapshot_date TEXT NOT NULL,
                    ai_name       TEXT NOT NULL,
                    ticker        TEXT NOT NULL,
                    shares        REAL NOT NULL,
                    avg_price     REAL NOT NULL,
                    PRIMARY KEY (snapshot_date, ai_name, ticker)
                );

                CREATE TABLE IF NOT EXISTS trade_pairs (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    ai_name        TEXT    NOT NULL,
                    ticker         TEXT    NOT NULL,
                    entry_date     TEXT    NOT NULL,
                    entry_time     TEXT    NOT NULL DEFAULT '',
                    entry_price    REAL    NOT NULL,
                    entry_shares   REAL    NOT NULL,
                    entry_session  TEXT    NOT NULL DEFAULT '',
                    entry_reason   TEXT    NOT NULL DEFAULT '',
                    exit_date      TEXT    NOT NULL,
                    exit_time      TEXT    NOT NULL DEFAULT '',
                    exit_price     REAL    NOT NULL,
                    exit_shares    REAL    NOT NULL,
                    exit_session   TEXT    NOT NULL DEFAULT '',
                    exit_trigger   TEXT    NOT NULL DEFAULT '',
                    exit_reason    TEXT    NOT NULL DEFAULT '',
                    realized_pnl   REAL    NOT NULL DEFAULT 0.0,
                    pnl_pct        REAL    NOT NULL DEFAULT 0.0,
                    hold_days      INTEGER NOT NULL DEFAULT 0,
                    mfe_pct        REAL    NOT NULL DEFAULT 0.0,
                    mae_pct        REAL    NOT NULL DEFAULT 0.0
                );

                CREATE INDEX IF NOT EXISTS idx_trade_pairs_ai_exit
                    ON trade_pairs (ai_name, exit_date);

                CREATE INDEX IF NOT EXISTS idx_trade_pairs_ai_ticker_entry
                    ON trade_pairs (ai_name, ticker, entry_date);

                CREATE TABLE IF NOT EXISTS ml_feature_cache (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    ai_name       TEXT NOT NULL,
                    ticker        TEXT NOT NULL,
                    entry_date    TEXT NOT NULL,
                    features_json TEXT NOT NULL,
                    created_at    TEXT NOT NULL,
                    UNIQUE(ai_name, ticker, entry_date)
                );
            """)

            # 기존 trade_history 테이블 마이그레이션 — 컬럼 추가 (멱등)
            for _col, _ddl in (
                ("trade_date", "ALTER TABLE trade_history ADD COLUMN trade_date TEXT NOT NULL DEFAULT ''"),
                ("trade_time", "ALTER TABLE trade_history ADD COLUMN trade_time TEXT NOT NULL DEFAULT ''"),
            ):
                try:
                    conn.execute(_ddl)
                    logger.info(f"[DB] trade_history 마이그레이션 — {_col} 컬럼 추가")
                except sqlite3.OperationalError:
                    pass  # 이미 존재함

            # trade_pairs ML 피처 컬럼 마이그레이션 (Phase 0-A)
            self._migrate_trade_pairs(conn)

    # ── Schema migration helpers ─────────────────────────────────────────────

    def _migrate_trade_pairs(self, conn: sqlite3.Connection) -> None:
        """
        trade_pairs 테이블에 ML 피처 컬럼(_ENTRY_COLUMNS)을 멱등으로 추가한다.
        이미 존재하는 컬럼은 건너뛴다. 기존 레코드는 DEFAULT 값으로 채워진다.
        """
        existing = {r[1] for r in conn.execute("PRAGMA table_info(trade_pairs)").fetchall()}
        added = []
        for col_name, col_def in _ENTRY_COLUMNS:
            if col_name not in existing:
                conn.execute(f"ALTER TABLE trade_pairs ADD COLUMN {col_name} {col_def}")
                added.append(col_name)
        if added:
            conn.commit()
            logger.info(f"[DB] trade_pairs ML 피처 컬럼 {len(added)}개 추가: {added}")

    # ── Connection helper ────────────────────────────────────────────────────

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    # ── Idempotency helpers ─────────────────────────────────────────────────

    def has_trades_today(self, date_str: str) -> bool:
        """오늘 날짜로 기록된 매매 이력이 하나라도 있으면 True (재실행 감지)."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM trade_history WHERE trade_date = ?",
                (date_str,),
            ).fetchone()
        return bool(row[0] > 0)

    def delete_trades_today(self, date_str: str) -> int:
        """오늘 날짜의 trade_history + trade_pairs 레코드를 모두 삭제. 삭제된 trade_history 건수를 반환."""
        with self._lock, self._connect() as conn:
            conn.execute(
                "DELETE FROM trade_history WHERE trade_date = ?",
                (date_str,),
            )
            count = conn.execute("SELECT changes()").fetchone()[0]
            conn.execute(
                "DELETE FROM trade_pairs WHERE exit_date = ?",
                (date_str,),
            )
        return count

    def save_daily_snapshot(
        self,
        date_str:     str,
        ai_name:      str,
        cash:         float,
        realized_pnl: float,
        peak_equity:  float,
    ) -> None:
        """BOD(장 시작 전) 지갑 상태를 daily_snapshots에 저장 (UPSERT)."""
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_snapshots
                    (snapshot_date, ai_name, cash, realized_pnl, peak_equity)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(snapshot_date, ai_name) DO UPDATE SET
                    cash         = excluded.cash,
                    realized_pnl = excluded.realized_pnl,
                    peak_equity  = excluded.peak_equity
                """,
                (date_str, ai_name, cash, realized_pnl, peak_equity),
            )

    def save_daily_position_snapshot(
        self,
        date_str:  str,
        ai_name:   str,
        ticker:    str,
        shares:    float,
        avg_price: float,
    ) -> None:
        """BOD 포지션 상태를 daily_position_snapshots에 저장 (UPSERT)."""
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO daily_position_snapshots
                    (snapshot_date, ai_name, ticker, shares, avg_price)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(snapshot_date, ai_name, ticker) DO UPDATE SET
                    shares    = excluded.shares,
                    avg_price = excluded.avg_price
                """,
                (date_str, ai_name, ticker, shares, avg_price),
            )

    def load_daily_snapshot(self, date_str: str, ai_name: str) -> Optional[dict]:
        """BOD 지갑 스냅샷 로드. 없으면 None."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT cash, realized_pnl, peak_equity "
                "FROM daily_snapshots WHERE snapshot_date = ? AND ai_name = ?",
                (date_str, ai_name),
            ).fetchone()
        if row is None:
            return None
        return {
            "cash":         row["cash"],
            "realized_pnl": row["realized_pnl"],
            "peak_equity":  row["peak_equity"],
        }

    def load_daily_position_snapshots(
        self, date_str: str, ai_name: str
    ) -> List[Tuple[str, float, float]]:
        """BOD 포지션 스냅샷 로드. 반환: [(ticker, shares, avg_price), ...]"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT ticker, shares, avg_price "
                "FROM daily_position_snapshots WHERE snapshot_date = ? AND ai_name = ?",
                (date_str, ai_name),
            ).fetchall()
        return [(r["ticker"], r["shares"], r["avg_price"]) for r in rows]

    def get_today_sells(self, ai_name: str, date_str: str) -> List[str]:
        """오늘 청산(SELL)된 ticker 목록 반환 — BOD 복원 시 중복 청산 방지용."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT ticker FROM trade_history "
                "WHERE ai_name = ? AND trade_date = ? AND action = 'SELL'",
                (ai_name, date_str),
            ).fetchall()
        return [r["ticker"] for r in rows]

    def get_entry_date(self, ai_name: str, ticker: str) -> Optional[str]:
        """
        AI의 특정 티커 가장 최근 BUY 진입일 반환.
        SwingAI _check_swing_exits() same-day guard 및 TimeStop hold_days 계산용.
        Returns: 'YYYY-MM-DD' 또는 None (BUY 기록 없음)
        """
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT trade_date FROM trade_history
                WHERE ai_name = ? AND ticker = ? AND action = 'BUY'
                ORDER BY id DESC LIMIT 1
                """,
                (ai_name, ticker),
            ).fetchone()
        return row["trade_date"] if row else None

    def get_today_confirmed_sells(self, date_str: str) -> dict:
        """
        오늘 날짜에 완성된 trade_pairs (BUY→SELL) 기준으로
        {ai_name: set(ticker)} 반환 — BOD 복원 시 중복 청산 방지용.

        trade_history 대신 trade_pairs를 쓰는 이유:
          trade_history에는 부분 실행 시 phantom SELL이 남을 수 있으나
          trade_pairs는 SELL 실행 완료 시점에 원자적으로 기록된다.
        """
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT ai_name, ticker FROM trade_pairs WHERE exit_date = ?",
                (date_str,),
            ).fetchall()
        result: dict = {}
        for r in rows:
            result.setdefault(r["ai_name"], set()).add(r["ticker"])
        return result

    def reset_all(self, preserve_trade_pairs: bool = False) -> None:
        """
        전체 포트폴리오 데이터 초기화.

        배치 백테스트 시작 시 1회 호출 — 이전 실행 잔재를 제거하고
        첫 날부터 initial_capital로 깨끗하게 시작한다.
        라이브 실행에서는 절대 호출하지 말 것.

        Args:
            preserve_trade_pairs: True면 trade_pairs 테이블을 삭제하지 않는다.
                ML 학습 데이터 보호 목적 — 누적 매매 쌍 기록을 유지한 채
                포트폴리오 상태만 리셋한다.
        """
        with self._lock, self._connect() as conn:
            conn.executescript("""
                DELETE FROM wallets;
                DELETE FROM positions;
                DELETE FROM trade_history;
                DELETE FROM daily_snapshots;
                DELETE FROM daily_position_snapshots;
                DELETE FROM ml_feature_cache;
            """)
            if not preserve_trade_pairs:
                conn.execute("DELETE FROM trade_pairs;")
        self._pending_features.clear()
        _tp_note = " (trade_pairs 보존)" if preserve_trade_pairs else ""
        logger.info(f"[DB] 전체 초기화 완료 (배치 테스트 fresh start){_tp_note}")

    def clear_positions_for(self, ai_name: str) -> None:
        """롤백 시 현재 positions 테이블에서 해당 AI 포지션을 전부 삭제."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM positions WHERE ai_name = ?", (ai_name,))

    # ── Read operations ──────────────────────────────────────────────────────

    def load_wallet(self, ai_name: str) -> Optional[dict]:
        """
        wallets 테이블에서 AI의 잔고 정보를 읽는다.
        레코드가 없으면 None 반환 (최초 실행 판단용).
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT cash, realized_pnl, peak_equity, total_equity "
                "FROM wallets WHERE ai_name = ?",
                (ai_name,),
            ).fetchone()
        if row is None:
            return None
        return {
            "cash":         row["cash"],
            "realized_pnl": row["realized_pnl"],
            "peak_equity":  row["peak_equity"],
            "total_equity": row["total_equity"],
        }

    def load_positions(self, ai_name: str) -> List[Tuple[str, float, float]]:
        """
        positions 테이블에서 AI의 보유 종목을 읽는다.
        반환: [(ticker, shares, avg_price), ...]
        """
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT ticker, shares, avg_price FROM positions WHERE ai_name = ?",
                (ai_name,),
            ).fetchall()
        return [(r["ticker"], r["shares"], r["avg_price"]) for r in rows]

    # ── Write operations ─────────────────────────────────────────────────────

    def upsert_wallet(
        self,
        ai_name:      str,
        cash:         float,
        realized_pnl: float,
        peak_equity:  float,
        total_equity: float,
    ) -> None:
        """wallets 테이블에 AI 잔고를 INSERT 또는 UPDATE."""
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO wallets (ai_name, cash, realized_pnl, peak_equity, total_equity, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(ai_name) DO UPDATE SET
                    cash         = excluded.cash,
                    realized_pnl = excluded.realized_pnl,
                    peak_equity  = excluded.peak_equity,
                    total_equity = excluded.total_equity,
                    updated_at   = excluded.updated_at
                """,
                (ai_name, cash, realized_pnl, peak_equity, total_equity,
                 datetime.now().isoformat(timespec="seconds")),
            )

    def upsert_position(
        self,
        ai_name:   str,
        ticker:    str,
        shares:    float,
        avg_price: float,
    ) -> None:
        """positions 테이블에 포지션을 INSERT 또는 UPDATE."""
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO positions (ai_name, ticker, shares, avg_price)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(ai_name, ticker) DO UPDATE SET
                    shares    = excluded.shares,
                    avg_price = excluded.avg_price
                """,
                (ai_name, ticker, shares, avg_price),
            )

    def delete_position(self, ai_name: str, ticker: str) -> None:
        """포지션이 전량 청산되면 positions 테이블에서 삭제."""
        with self._lock, self._connect() as conn:
            conn.execute(
                "DELETE FROM positions WHERE ai_name = ? AND ticker = ?",
                (ai_name, ticker),
            )

    def insert_trade(
        self,
        ai_name:      str,
        ticker:       str,
        action:       str,
        price:        float,
        shares:       float,
        realized_pnl: float,
        reason:       str,
        session:      str,
    ) -> None:
        """trade_history 테이블에 매매 내역을 기록."""
        now       = datetime.now()
        trade_time = now.strftime("%H:%M:%S")
        timestamp  = now.strftime("%Y-%m-%d %H:%M:%S")
        # 백테스트 모드: BACKTEST_DATE를 trade_date로 사용 (wall-clock date가 아닌 시뮬 날짜)
        from src.config.settings import BACKTEST_DATE as _BD
        today = _BD.isoformat() if _BD is not None else now.strftime("%Y-%m-%d")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO trade_history
                    (trade_date, trade_time, timestamp, ai_name, ticker, action, price, shares, realized_pnl, reason, session)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    today, trade_time, timestamp,
                    ai_name, ticker, action,
                    round(price, 2), round(shares, 4),
                    round(realized_pnl, 2),
                    reason[:500] if reason else "",  # 긴 reason 잘라냄
                    session,
                ),
            )

    def insert_trade_with_pair(
        self,
        ai_name:       str,
        ticker:        str,
        action:        str,
        price:         float,
        shares:        float,
        realized_pnl:  float,
        reason:        str,
        session:       str,
        exit_trigger:  str = "",
        avg_price:     float = 0.0,
    ) -> None:
        """
        trade_history에 매매 내역을 기록한다.
        action == 'SELL' 이면 trade_pairs에도 BUY→SELL 완성 레코드를 원자적으로 추가한다.

        trade_pairs 기록 시:
          - trade_history에서 해당 AI+ticker의 가장 최근 BUY 레코드를 조회한다.
          - pnl_pct = realized_pnl / (entry_price × entry_shares) × 100
          - hold_days = exit_date - entry_date (캘린더 일수)
          - mfe_pct / mae_pct: reason 문자열에서 'MFE:±X.XX%' 패턴을 파싱한다.
            (live_trading_engine가 EOD exit reason에 심어둔 값)
        """
        import re as _re
        from datetime import date as _date

        now        = datetime.now()
        trade_time = now.strftime("%H:%M:%S")
        timestamp  = now.strftime("%Y-%m-%d %H:%M:%S")
        reason_trimmed = (reason or "")[:500]
        # 백테스트 모드: BACKTEST_DATE를 trade_date로 사용
        from src.config.settings import BACKTEST_DATE as _BD
        today = _BD.isoformat() if _BD is not None else now.strftime("%Y-%m-%d")

        with self._lock, self._connect() as conn:
            # ① trade_history 공통 INSERT
            conn.execute(
                """
                INSERT INTO trade_history
                    (trade_date, trade_time, timestamp, ai_name, ticker, action,
                     price, shares, realized_pnl, reason, session)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    today, trade_time, timestamp,
                    ai_name, ticker, action,
                    round(price, 2), round(shares, 4),
                    round(realized_pnl, 2),
                    reason_trimmed,
                    session,
                ),
            )

            if action != "SELL":
                return

            # ② SELL 전용 — 가장 최근 BUY 레코드 조회
            buy_row = conn.execute(
                """
                SELECT trade_date, trade_time, price, shares, session, reason
                FROM trade_history
                WHERE ai_name = ? AND ticker = ? AND action = 'BUY'
                ORDER BY id DESC LIMIT 1
                """,
                (ai_name, ticker),
            ).fetchone()

            if buy_row is None:
                # BUY 기록이 없으면 pair를 만들 수 없다 (희귀 케이스)
                logger.warning(
                    f"[DB] trade_pairs: {ai_name}/{ticker} SELL 기록 시 BUY 미발견 — pair 생략"
                )
                return

            entry_date    = buy_row["trade_date"]
            entry_time    = buy_row["trade_time"]
            entry_price   = buy_row["price"]
            entry_shares  = buy_row["shares"]
            entry_session = buy_row["session"] or ""
            entry_reason  = (buy_row["reason"] or "")[:500]

            # pnl_pct
            cost = entry_price * entry_shares
            pnl_pct = round((realized_pnl / cost * 100) if cost > 0 else 0.0, 4)

            # hold_days
            try:
                ed = _date.fromisoformat(entry_date)
                xd = _date.fromisoformat(today)
                hold_days = (xd - ed).days
            except (ValueError, TypeError):
                hold_days = 0

            # MFE / MAE — reason 문자열에서 파싱 (실제 주입 형식: "MFE=+1.23%" "MAE=-0.45%")
            mfe_pct = 0.0
            mae_pct = 0.0
            if reason_trimmed:
                m = _re.search(r"MFE[=:]([+-]?\d+\.\d+)%", reason_trimmed)
                if m:
                    mfe_pct = round(float(m.group(1)), 4)
                m = _re.search(r"MAE[=:]([+-]?\d+\.\d+)%", reason_trimmed)
                if m:
                    mae_pct = round(float(m.group(1)), 4)

            cur = conn.execute(
                """
                INSERT INTO trade_pairs
                    (ai_name, ticker,
                     entry_date, entry_time, entry_price, entry_shares, entry_session, entry_reason,
                     exit_date,  exit_time,  exit_price,  exit_shares,  exit_session,  exit_trigger, exit_reason,
                     realized_pnl, pnl_pct, hold_days, mfe_pct, mae_pct)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ai_name, ticker,
                    entry_date, entry_time, round(entry_price, 2), round(entry_shares, 4),
                    entry_session, entry_reason,
                    today, trade_time, round(price, 2), round(shares, 4),
                    session, exit_trigger, reason_trimmed,
                    round(realized_pnl, 2), pnl_pct, hold_days, mfe_pct, mae_pct,
                ),
            )
            logger.info(
                f"[DB] trade_pairs 기록: {ai_name} {ticker} "
                f"{entry_date}@{entry_price:.0f}→{today}@{price:.0f} "
                f"PnL={realized_pnl:+.0f}({pnl_pct:+.2f}%) hold={hold_days}d"
            )

            # ③ ML 피처 적용 — ①인메모리 우선, 없으면 ②DB 영속 캐시 조회
            import json as _json
            _feat = self._pending_features.pop((ai_name, ticker, entry_date), None)
            if _feat is None:
                # 멀티데이 포지션 — DB 캐시에서 복원
                _cache_row = conn.execute(
                    "SELECT features_json FROM ml_feature_cache "
                    "WHERE ai_name = ? AND ticker = ? AND entry_date = ?",
                    (ai_name, ticker, entry_date),
                ).fetchone()
                if _cache_row:
                    try:
                        _feat = _json.loads(_cache_row[0])
                    except Exception:
                        _feat = None
                    conn.execute(
                        "DELETE FROM ml_feature_cache "
                        "WHERE ai_name = ? AND ticker = ? AND entry_date = ?",
                        (ai_name, ticker, entry_date),
                    )
            if _feat:
                set_clause = ", ".join(f"{k} = ?" for k in _feat)
                vals = list(_feat.values()) + [cur.lastrowid]
                conn.execute(
                    f"UPDATE trade_pairs SET {set_clause} WHERE id = ?",
                    vals,
                )
                logger.debug(
                    f"[DB] ML 피처 적용: {ai_name}/{ticker} id={cur.lastrowid} "
                    f"rsi={_feat.get('entry_rsi14', -1.0):.1f} "
                    f"vol_r={_feat.get('entry_vol_ratio', 1.0):.2f} "
                    f"mtf={_feat.get('entry_monthly_tf', 0.5):.2f}"
                )

    def update_trade_pair_features(
        self,
        ai_name:    str,
        ticker:     str,
        entry_date: str,   # "YYYY-MM-DD"
        features:   dict,  # {컬럼명: 값} — _ENTRY_COLUMNS 키만 허용
    ) -> None:
        """
        BUY 체결 직후 ML 진입 지표를 임시 캐시에 저장한다.

        trade_pairs 행은 SELL 시점에 INSERT되므로, BUY 시점에는 UPDATE할 행이 없다.
        2단계 캐시:
          ① _pending_features (인메모리) — 당일 청산(MORNING→AFTERNOON) 빠른 경로
          ② ml_feature_cache (SQLite) — 멀티데이 포지션(다음 subprocess에서 SELL)을 위한 영속 저장
        record_trade()의 SELL INSERT 직후 ① 우선, 없으면 ② 조회 후 lastrowid로 적용한다.
        """
        import json as _json
        if not features:
            return
        _allowed = {col for col, _ in _ENTRY_COLUMNS}
        safe = {k: v for k, v in features.items() if k in _allowed}
        if not safe:
            return
        # ① 인메모리 캐시
        key = (ai_name, ticker, entry_date)
        self._pending_features[key] = safe
        # ② DB 영속 캐시 (멀티데이 포지션 대비)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with self._lock, self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO ml_feature_cache
                        (ai_name, ticker, entry_date, features_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (ai_name, ticker, entry_date, _json.dumps(safe), now_str),
                )
        except Exception as exc:
            logger.debug(f"[DB] ml_feature_cache 저장 실패 {ai_name}/{ticker}: {exc}")
        logger.debug(f"[DB] ML 피처 캐시 저장: {ai_name}/{ticker} entry={entry_date} ({len(safe)}개)")


# ── 싱글톤 ──────────────────────────────────────────────────────────────────
db_manager = DatabaseManager()
