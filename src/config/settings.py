import os
import datetime
from pathlib import Path

# Base Directory
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"

# DATA_DIR must exist (used for DB and other persistent files)
os.makedirs(DATA_DIR, exist_ok=True)

# ── 백테스트 모드 ─────────────────────────────────────────────────────────────
# 환경변수 BACKTEST_DATE=YYYY-MM-DD 를 설정하면 백테스트 모드로 동작한다.
#
# 효과:
#   - USLiveCrawler / SentimentCrawler → 실시간 크롤링 skip
#     · 해당 날짜 스냅샷이 있으면 로드, 없으면 중립값(0.5 / 1.0) 사용
#   - DataLoader (yfinance) → end=BACKTEST_DATE+1d 로 OHLCV 범위 고정
#     → 미래 데이터 유출(look-ahead bias) 차단
#   - DB 멱등성 체크는 BACKTEST_DATE 기준으로 동작
# ─────────────────────────────────────────────────────────────────────────────
_backtest_env = os.getenv("BACKTEST_DATE", "").strip()
BACKTEST_DATE: datetime.date | None = None

# ── KRX OpenAPI 키 (openapi.krx.co.kr) ─────────────────────────────────────
# 발급: https://openapi.krx.co.kr  →  ROE, 부채비율, 순이익률 등 재무지표 제공
# 미설정 시 KRX OpenAPI 연간 캐시 조회 스킵 (pykrx PER/PBR/DIV 만으로 동작)
KRX_OPENAPI_KEY: str = os.getenv("OPENAPI_KRX_API_KEY", "")

# ── DART OpenAPI 키 (opendart.fss.or.kr) ────────────────────────────────────
# 발급: https://opendart.fss.or.kr → 인증키 신청/관리 (무료, 즉시 발급)
# ROE, 부채비율, 유동비율, 순이익률, 매출증가율 제공 (재무제표 원본 기반 계산)
DART_API_KEY: str = os.getenv("OPENAPI_DART_API_KEY", "")
if _backtest_env:
    try:
        BACKTEST_DATE = datetime.date.fromisoformat(_backtest_env)
    except ValueError:
        pass  # 잘못된 형식이면 무시 (라이브 모드로 동작)

# NOTE: All output subdirectories (log, briefing, script, raw) are routed
# through DailyOutputDir (src/utils/output_dir.py) → data/YYYYMMDD/{subdir}/
# Do NOT add static output path vars here.

DEBUG_MODE = True
LOG_LEVEL = "DEBUG"

# --- Capital & Risk ---
# QA Micro-Capital → 1,000,000 KRW per AI (× 4 AIs = 4,000,000 total)
# 1-share override in execution_engine.py ensures fills when cash >= price.
# Stocks above 100k (Samsung 190k, Ecopro BM 164k) trigger 1-share buy.
# Stocks above 300k (SK Hynix 955k, Hanmi 312k) are rejected cleanly.
TEST_MODE        = True
CAPITAL_PER_AI   = 1_000_000.0
TOTAL_CAPITAL    = CAPITAL_PER_AI * 4   # 4,000,000 KRW

RISK_CONFIG = {
    "total_capital": TOTAL_CAPITAL,
    "confidence_threshold": 40.0,
}

# --- Session Execution Weights ---
# Key = strategy.name.lower().replace("ai", "")
SESSION_WEIGHTS = {
    "MORNING": {
        "emotional":   0.45,    # EmotionalAI  — high reactivity at open
        "hunter":      0.35,    # HunterAI     — breakout/volume explosion hunter at open
        "statistical": 0.20,    # StatisticalAI — stability filter
        "swing":       0.00,    # SwingAI       — inactive at open (needs trend data)
    },
    "AFTERNOON": {
        "statistical": 0.55,    # StatisticalAI — probability focus
        "swing":       0.45,    # SwingAI       — multi-day trend confirmation
        "hunter":      0.00,    # HunterAI      — BLOCKED: 45분 전략이 AFTERNOON 후반 EOD 강제청산에 취약
        "emotional":   0.00,    # EmotionalAI   — P49 시도 무효, BLOCKED 유지
    },
}

# --- Strategy Config ---
STRATEGY_CONFIG = {
    "emotional":   {"enabled": True, "k": 0.1, "scale": 25},
    "statistical": {"enabled": True, "vol_weight": 20, "stab_weight": 15},
    "swing":       {"enabled": True, "base_score": 30, "trend_weight": 10},
}

# --- ML Ensemble 토글 (per-AI) ---
# True  = ModelRegistry 모델 로드 후 앙상블 적용 (rule_score 블렌딩)
# False = 룰 기반 점수만 사용 (ML 완전 비활성화)
ML_AI_ENABLED: dict = {
    "StatisticalAI": True,   # 2026-05-11: Meta-labeling 이진 게이트로 전환
    "SwingAI":       False,  # 2026-04-23: Gate 6 실패 (Walk-Forward 4/12 +EV, EV -1.49%) → 신호 품질 개선까지 ML 보류
    "HunterAI":      True,   # 4 hard filter 강점, ML 보조 역할
    "EmotionalAI":   True,   # 샘플 365건, 실험적
}

# --- StatisticalAI Meta-labeling threshold ---
# ML이 P(win) >= threshold 이상일 때만 거래 허용 (이진 게이트)
# 2026-05-11 Loop1 그리드 서치: ml_prob mean=0.384 (과소예측)
# OOS: 0.40→EV+186%(n=69), 0.55→EV+113%(n=36) → 0.40이 총EV 최대
STAT_ML_META_THRESHOLD: float = float(os.getenv("STAT_ML_META_THRESHOLD", "0.40"))

# --- EmotionalAI BULL ML Meta-labeling threshold ---
# BULL 레짐 HYPE 신호 품질 게이트: P(rr_hit≥3x) >= threshold만 허용
# 학습: 165건 (2023-01~2026-04), AUC=0.81, thr=0.30 초기값 (백테스트 후 조정)
EMO_BULL_ML_THRESHOLD: float = float(os.getenv("EMO_BULL_ML_THRESHOLD", "0.30"))

# --- HunterAI ML Meta-labeling threshold ---
# EOD 볼륨 2.0x 완화 + ML 이진 게이트로 품질 보상
# 학습: 683건 (2023-01~2026-04, vol_thr=2.0), XGB AUC=0.7207 LGBM AUC=0.7537
HUNTER_ML_META_THRESHOLD: float = float(os.getenv("HUNTER_ML_META_THRESHOLD", "0.45"))

# --- SwingAI BEAR 예외 경로 ---
# BEAR(gidx<0.55)에서 코스피 대비 상대강도 >= 임계값 + 외국인/기관 순매수 시 예외 진입 허용
SWING_BEAR_RS_THRESHOLD: float = float(os.getenv("SWING_BEAR_RS_THRESHOLD", "3.0"))

# --- SwingAI KOSPI BEAR→SIDEWAYS bypass ---
# US BEAR(gidx<0.55)지만 KOSPI 20d 횡보 시 BEAR_MARKET_BLOCK 우회, SIDEWAYS 취급
# bypass_threshold: BULL→SIDEWAYS(0.03)보다 넓게 설정 — 월간 -3~4% 횡보도 포함
# bypass_min_gidx: 0.35 (극단 BEAR gidx<0.35 제외, 202404 미국 최저점 ~0.35 고려)
SWING_BEAR_KOSPI_BYPASS_MIN_GIDX: float = float(
    os.getenv("SWING_BEAR_KOSPI_BYPASS_MIN_GIDX", "0.35")
)
SWING_BEAR_KOSPI_BYPASS_THRESHOLD: float = float(
    os.getenv("SWING_BEAR_KOSPI_BYPASS_THRESHOLD", "0.05")
)
# SIDEWAYS 레짐 RS 필터 최소 임계값: 1.03(3% 초과) → 1.00(동등 이상) 완화 (2026-05-13)
SWING_SIDEWAYS_RS_MIN: float = float(os.getenv("SWING_SIDEWAYS_RS_MIN", "1.00"))

# --- SwingAI SIDEWAYS 병렬 경로 (Branch A: 개별종목 모멘텀) ---
# 기존 추세추종(MA60+주봉MA 요건) 과 병렬로 실행. SIDEWAYS 레짐 전용.
# Phase 1: Branch A (모멘텀 RS 선도주) 만 활성. Branch B(평균회귀)는 Phase 2에서 추가.
SWING_SIDEWAYS_BRANCH_ENABLED: bool = (
    os.getenv("SWING_SIDEWAYS_BRANCH_ENABLED", "1") == "1"
)
SWING_SIDEWAYS_BRANCH_GIDX_LO: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_GIDX_LO", "0.55")
)
SWING_SIDEWAYS_BRANCH_GIDX_HI: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_GIDX_HI", "0.68")
)
# KOSPI 20d return 절대값 상한: 이를 초과하면 지수가 실제로 추세 중 → 병렬 경로 비활성
SWING_SIDEWAYS_BRANCH_KOSPI_ABS_MAX: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_KOSPI_ABS_MAX", "0.08")
)
# ADX proxy 최소값 (0.25 ≈ ADX 14 등가 — SIDEWAYS에서 0.40은 과도)
SWING_SIDEWAYS_BRANCH_ADX_MIN: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_ADX_MIN", "0.25")
)
# 5일 RS vs KOSPI 최소 아웃퍼폼 (%) — 5d 창으로 전환, 1.5%로 완화
SWING_SIDEWAYS_BRANCH_RS_MIN: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_RS_MIN", "1.5")
)
# Branch A 외국인 Hard Veto: 5일 inst_net 비율 (시총 대비) — 대략적 프록시
SWING_SIDEWAYS_BRANCH_A_FOREIGN_VETO: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_A_FOREIGN_VETO", "-0.001")
)

# --- SwingAI Branch A 52W RS Universe Filter (Codex Priority #3, 2026-05-15) ---
# Codex 권고: Branch A 후보군을 52주 고가 근접 + 3개월 강한 모멘텀 종목으로 제한
# 단순화: universe percentile / sector RS 생략 (pipeline 변경 회피)
SWING_BRANCH_A_RS_FILTER_ENABLED: bool = (
    os.getenv("SWING_BRANCH_A_RS_FILTER_ENABLED", "1") == "1"
)
# close / 252d_high 비율 최소값 (0.85 = 15% 이내)
SWING_BRANCH_A_52W_DIST_MIN: float = float(
    os.getenv("SWING_BRANCH_A_52W_DIST_MIN", "0.85")
)
# 60거래일 (3개월 근사) 수익률 최소값
SWING_BRANCH_A_3M_RETURN_MIN: float = float(
    os.getenv("SWING_BRANCH_A_3M_RETURN_MIN", "0.05")
)

# --- SwingAI SIDEWAYS 병렬 경로 (Branch B: 평균회귀 / 눌림목 반등) ---
# 한국 역전효과 연구(1983-2023) 기반. SIDEWAYS 레짐 전용 fallback (Branch A 다음).
# Phase 2 (2026-05-14) — Codex 리뷰 반영: BEAR-원점 차단, 외인 감속 조건, MA60 보강, 세션캡
SWING_SIDEWAYS_BRANCH_B_ENABLED: bool = (
    os.getenv("SWING_SIDEWAYS_BRANCH_B_ENABLED", "1") == "1"
)
# 진입 조건
SWING_SIDEWAYS_BRANCH_B_RSI_MAX: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_RSI_MAX", "42.0")
)
SWING_SIDEWAYS_BRANCH_B_ZSCORE_MAX: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_ZSCORE_MAX", "-1.5")
)
SWING_SIDEWAYS_BRANCH_B_BB_MULT: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_BB_MULT", "1.005")
)
SWING_SIDEWAYS_BRANCH_B_MA60_FLOOR: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_MA60_FLOOR", "0.97")
)
# MA60 floor 보강 (Codex Q3)
SWING_SIDEWAYS_BRANCH_B_ADX_MAX: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_ADX_MAX", "0.60")
)
SWING_SIDEWAYS_BRANCH_B_MA60_SLOPE_MIN: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_MA60_SLOPE_MIN", "-0.005")
)
SWING_SIDEWAYS_BRANCH_B_STOCK_3D_MIN: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_STOCK_3D_MIN", "-0.06")
)
# 시장 안정 게이트 (Codex Q1) — 3d 데이터 부재로 5d만 적용
SWING_SIDEWAYS_BRANCH_B_KOSPI_5D_MIN: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_KOSPI_5D_MIN", "-0.015")
)
# 외인 감속 조건부 veto (Codex Q2)
SWING_SIDEWAYS_BRANCH_B_FOREIGN_VETO_BASE: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_FOREIGN_VETO_BASE", "-0.001")
)
SWING_SIDEWAYS_BRANCH_B_FOREIGN_VETO_RELAXED: float = float(
    os.getenv("SWING_SIDEWAYS_BRANCH_B_FOREIGN_VETO_RELAXED", "-0.002")
)
# A+B 합산 세션 캡 (Codex Q4 — Phase 2 보수적 시작)
# 2026-05-18 P1 enhancement: 1 → 2 (Codex 4ai 강화 P1 권고, 거래수 증대)
SWING_SIDEWAYS_BRANCH_SESSION_CAP: int = int(
    os.getenv("SWING_SIDEWAYS_BRANCH_SESSION_CAP", "2")
)
# P13 regime-aware CAP guard (2026-05-18): CAP=2 2번째 fire 차단 조건
# market_20d < floor 또는 vix_proxy >= ceil이면 2번째 fire 차단 (BEAR-bleed 방지)
SWING_SIDEWAYS_CAP2_M20_FLOOR: float = float(
    os.getenv("SWING_SIDEWAYS_CAP2_M20_FLOOR", "-0.02")
)
SWING_SIDEWAYS_CAP2_VIX_CEIL: float = float(
    os.getenv("SWING_SIDEWAYS_CAP2_VIX_CEIL", "22.0")
)

# --- SwingAI BEAR Stress Hard Gate (Codex Priority #1, 2026-05-14) ---
# 시장이 심하게 스트레스 받을 때 Branch A 차단 + Branch B는 5d>-2%일 때만 허용
# 기존 BEAR_KOSPI_BYPASS / BEAR_MARKET_BLOCK 위에 추가되는 상위 가드.
SWING_BEAR_STRESS_ENABLED: bool = (
    os.getenv("SWING_BEAR_STRESS_ENABLED", "1") == "1"
)
SWING_BEAR_STRESS_20D_THRESHOLD: float = float(
    os.getenv("SWING_BEAR_STRESS_20D_THRESHOLD", "-0.03")
)
SWING_BEAR_STRESS_5D_THRESHOLD: float = float(
    os.getenv("SWING_BEAR_STRESS_5D_THRESHOLD", "-0.01")
)
SWING_BEAR_STRESS_VIX_THRESHOLD: float = float(
    os.getenv("SWING_BEAR_STRESS_VIX_THRESHOLD", "22.0")
)

# --- SwingAI Volatility Switch (Codex Priority #2 simplified, 2026-05-15) ---
# vix_proxy 기반 단순화. Codex 원안의 realized_vol_20 252d percentile 회피
# vix_proxy = KOSPI 10일 실현변동성 × √252 (연환산) — 이미 realized_vol 등가
# 동작:
#   vix < SWING_VOL_SWITCH_LO     → 정상 (Branch A 허용)
#   SWING_VOL_SWITCH_LO ≤ vix <25 → HIGH VOL: Branch A 비활성, Branch B만
#   vix ≥ 25                      → 전면 차단 (기존 SwingAI VIX hard gate 유지)
SWING_VOL_SWITCH_ENABLED: bool = (
    os.getenv("SWING_VOL_SWITCH_ENABLED", "1") == "1"
)
SWING_VOL_SWITCH_LO: float = float(
    os.getenv("SWING_VOL_SWITCH_LO", "20.0")
)

# --- SwingAI Turnover-based A/B Classifier (Codex Priority #4, 2026-05-15) ---
# 회전율(turnover_20d) 기반 Soft Preference. Naver scraper 회피, 기존 market_cap snapshot 활용.
# turnover_20d = avg(volume * close) / market_cap_today
# HIGH TURN → Branch A score +bonus, LOW TURN → Branch B score +bonus
SWING_TURNOVER_CLASSIFIER_ENABLED: bool = (
    os.getenv("SWING_TURNOVER_CLASSIFIER_ENABLED", "1") == "1"
)
SWING_TURNOVER_HIGH_THRESHOLD: float = float(
    os.getenv("SWING_TURNOVER_HIGH_THRESHOLD", "0.003")
)
SWING_TURNOVER_LOW_THRESHOLD: float = float(
    os.getenv("SWING_TURNOVER_LOW_THRESHOLD", "0.001")
)
SWING_TURNOVER_BONUS_POINTS: float = float(
    os.getenv("SWING_TURNOVER_BONUS_POINTS", "5.0")
)

# --- Ranking ---
TOP_N_RANKING = 5

# --- Timestamps ---
def get_snapshot_timestamp() -> str:
    """Fresh millisecond-resolution timestamp for file versioning."""
    now = datetime.datetime.now()
    ts = now.strftime("%Y%m%d_%H%M%S%f")
    return ts[:-3]

RUN_TIMESTAMP = get_snapshot_timestamp()
DB_PATH  = DATA_DIR / "trading_sim_prod.db"

# ---------------------------------------------------------------------------
# KR_SECTOR_MAP  — Ticker -> KR sector label
#
# Used by:
#   - Aggregator: assigns sector to each ticker for risk layer grouping
#   - Strategy agents: looks up sector for score adjustment
#   - GlobalMarketContext helpers: get_sector_for(), get_sector_sentiment()
#   - USKRBridge: produced multiplier keys MUST match values here
#
# Korean stocks (KRX 6-digit) are the primary targets.
# Legacy US tickers kept for backward compatibility with unit tests.
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# KR_COMPANY_NAMES  — Ticker -> human-readable company name
#
# Used by trading desk logs and reporting for viewer-facing output.
# Viewers see "Samsung Electronics" not "005930".
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Inverse ETF — 1X ONLY
#
# 2X leverage/inverse ETFs (e.g. 252670) require mandatory KRX investor
# education + deposit and WILL cause live-broker API rejection errors.
# Only 1X inverse (114800 KODEX Inverse) is permitted in this system.
# ---------------------------------------------------------------------------
INVERSE_ETF_TICKERS:        list = ["114800", "176950", "251340"]   # 섹터별 대표 1X 인버스
INVERSE_ETF_NAMES:          dict = {
    "114800": "KODEX 인버스",
    "176950": "KODEX 코스피100인버스",
    "251340": "KODEX 코스닥150선물인버스",
}
INVERSE_BEARISH_THRESHOLD: float = 0.40             # global_index or sector score ↓ → hedge

# ---------------------------------------------------------------------------
# US-tracking ETFs — excluded from ALL strategy AIs (EmotionalAI, StatisticalAI, SwingAI).
# These ETFs mirror the US index directly; KRX technical signals (BB, RSI, MA20,
# momentum) are meaningless — the ETF simply follows the overnight US close.
# Any "oversold" or "momentum" reading reflects US market direction, not a
# tradeable Korean opportunity.
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# INVERSE_ETFS  — 1배수 인버스 ETF 식별자 (엄격히 1× 구조만 포함)
#
# 하락장(global_index < 0.40)에서 수익이 나는 1× 인버스 ETF.
# 이 티커들은 BEAR_MARKET_LOCKDOWN 및 RVOL 강화 필터를 우회(Bypass)하며
# 오히려 하락장에서 매수 확신도가 강화된다.
#
# ⚠ 2× 곱버스(252670 등), 채권/환율/섹터 인버스는 의도적으로 제외.
#   단기 헤지·하락 베팅 목적의 국장 1× 지수 인버스만 허용.
# ---------------------------------------------------------------------------
INVERSE_ETFS: frozenset = frozenset({
    "114800",  # KODEX 인버스       — KOSPI200 1× (거래량 1위)
    "123310",  # TIGER 인버스       — KOSPI200 1× (수수료 유리)
    # "252710" 제거 — TIGER 200선물인버스2X (2배 레버리지, 변동성 과도)
    "251340",  # 코스닥150선물인버스 — KOSDAQ150 1× (성장주 하락 대응)
})

# NOTE: 2× 이상 레버리지 ETF는 절대 금지 (불변 원칙) — CLAUDE.md 참조.
# 별도 차단 목록 불필요. INVERSE_ETFS에 1× 인버스만 포함함으로써 설계상 차단.

US_TRACKING_ETFS: frozenset = frozenset({
    "379800",  # KODEX S&P500
    "360750",  # TIGER S&P500
    "148020",  # KINDEX 미국S&P500
    "294400",  # KBSTAR 미국S&P500
    "133690",  # TIGER NASDAQ100
    "379810",  # KODEX NASDAQ100
    "453850",  # TIGER 미국나스닥100
    "395160",  # KBSTAR 미국나스닥100
    "276990",  # TIGER 미국S&P500선물(H)
    "459580",  # TIGER 미국S&P500TR
    "448290",  # ACE 미국S&P500
    "486290",  # TIGER US NASDAQ100 TARGET COVER
    "381170",  # TIGER 미국테크TOP10 INDXX
    "426410",  # ACE 미국빅테크TOP7 Plus
    # NOTE: 251340 = KODEX 코스닥150선물인버스 — 국장 인버스 ETF이므로 제외
})

KR_COMPANY_NAMES: dict = {
    # ── Inverse ETF (1X only — 2X leverage blocked) ──────────────────────────
    "114800": "KODEX Inverse",
    # ── SEMICONDUCTOR ────────────────────────────────────────────────────────
    "005930": "Samsung Electronics",
    "000660": "SK Hynix",
    "042700": "Hanmi Semiconductor",   # 반도체 후공정 장비, score 95
    "058470": "Lino Industries",       # 반도체 소켓/테스트, score 90 (replaces DB HiTek)
    # ── BATTERY ──────────────────────────────────────────────────────────────
    "373220": "LG Energy Solution",
    "086520": "Ecopro BM",
    "006400": "Samsung SDI",           # 삼성SDI, score 88 (replaces 에코프로 parent)
    "003670": "POSCO Future M",
    # ── AI_PLATFORM ──────────────────────────────────────────────────────────
    "035420": "NAVER",
    "035720": "Kakao",
    "323410": "Kakao Bank",            # 카카오뱅크 — internet fintech platform (replaces Solus)
    "012510": "Douzone Bizon",         # 더존비즈온 — ERP/cloud SaaS, score 86 (replaces Lutronic)
    # ── ENERGY ───────────────────────────────────────────────────────────────
    "096770": "SK Innovation",
    "010950": "S-Oil",
    "009830": "Hanwha Solutions",      # 한화솔루션 — solar/renewable energy (replaces HD현대 holding)
    "078930": "GS Holdings",
    # ── PLATFORM (디지털 콘텐츠/게임 플랫폼) ──────────────────────────────────
    "251270": "Netmarble",
    "293490": "Kakao Games",
    "035760": "CJ ENM",                # CJ ENM — OTT/콘텐츠 플랫폼 (replaces HanbitSoft)
    "253450": "Studio Dragon",         # 스튜디오드래곤 — K-드라마 제작 (replaces SM엔터→ENTERTAINMENT)
    # ── BIO ──────────────────────────────────────────────────────────────────
    "068270": "Celltrion",
    "207940": "Samsung Biologics",
    "128940": "Hanmi Pharma",          # 한미약품, score 84 (replaces SK Bioscience score 29)
    "145020": "Hugel",
    # ── FINANCE ──────────────────────────────────────────────────────────────
    "105560": "KB Financial Group",
    "055550": "Shinhan Financial",
    "086790": "Hana Financial",
    "316140": "Woori Financial",
    # ── DEFENSE ──────────────────────────────────────────────────────────────
    "012450": "Hanwha Aerospace",
    "047810": "Korea Aerospace Ind.",
    "082740": "Hanwha Systems",
    "079550": "LIG Nex1",              # LIG넥스원 — 유도무기/방산전자, score 92 (replaces 한화 holding)
    # ── ENTERTAINMENT ────────────────────────────────────────────────────────
    "035900": "JYP Entertainment",
    "352820": "HYBE",
    "122870": "YG Entertainment",
    "041510": "SM Entertainment",      # 4th K-pop label added (moved from PLATFORM)
    # ── AUTOMOBILE ───────────────────────────────────────────────────────────
    "005380": "Hyundai Motor",
    "000270": "Kia",
    "012330": "Hyundai Mobis",
    "204320": "HL Mando",              # HL만도 — 자동차 부품, score 58 (replaces Inji Controls)
    # ── SHIPBUILDING ─────────────────────────────────────────────────────────
    "009540": "HD Korea Shipbuilding",
    "010140": "Samsung Heavy Ind.",
    "042660": "Hanwha Ocean",
    "329180": "HD Hyundai Heavy Ind.",
    # ── SOFTWARE / GAME ──────────────────────────────────────────────────────
    "259960": "Krafton",
    "112040": "Wemade",
    "036570": "NCSoft",
    "263750": "Pearl Abyss",
    # ── REIT ─────────────────────────────────────────────────────────────────
    "088980": "Macquarie Infrastructure",
    "365550": "ESR Kendall Square REIT",
    "348950": "JR Global REIT",
    "293940": "Shinhan Alpha REIT",
    "330590": "Lotte REIT",
    # ── UTILITIES ────────────────────────────────────────────────────────────
    "015760": "KEPCO",
    "036460": "Korea Gas Corp.",
    "071320": "Korea District Heating",
    "052690": "KEPCO Engineering",
    "034020": "Doosan Enerbility",
    # ── CONSUMER STAPLES ─────────────────────────────────────────────────────
    "007310": "Ottogi",
    "097950": "CJ CheilJedang",
    "033780": "KT&G",
    "023530": "Lotte Shopping",
    "139480": "E-Mart",
}

# ---------------------------------------------------------------------------
# KR_SECTOR_MAP  — Ticker -> KR sector label
#
# Used by:
#   - Aggregator: assigns sector to each ticker for risk layer grouping
#   - Strategy agents: looks up sector for score adjustment
#   - GlobalMarketContext helpers: get_sector_for(), get_sector_sentiment()
#   - USKRBridge: produced multiplier keys MUST match values here
#
# Korean stocks (KRX 6-digit) are the primary targets.
# Legacy US tickers kept for backward compatibility with unit tests.
# ---------------------------------------------------------------------------

KR_SECTOR_MAP: dict = {
    # ── Inverse ETF ──────────────────────────────────────────────────────────
    "114800": "INVERSE",        # KODEX 인버스 (KOSPI 200)
    "123310": "INVERSE",        # TIGER 인버스 (KOSPI 200)
    "252710": "INVERSE",        # RISE 200인버스 (KOSPI 200 1×)
    "251340": "INVERSE",        # KODEX 코스닥150선물인버스

    # ── SEMICONDUCTOR ────────────────────────────────────────────────────────
    "005930": "SEMICONDUCTOR",  # Samsung Electronics
    "000660": "SEMICONDUCTOR",  # SK Hynix
    "000990": "SEMICONDUCTOR",  # DB HiTek — 파운드리
    "042700": "SEMICONDUCTOR",  # Hanmi Semiconductor — 후공정 장비
    "066970": "SEMICONDUCTOR",  # LG Innotek — 카메라모듈/기판
    "005290": "SEMICONDUCTOR",  # Wonik IPS — CVD 증착 장비
    "102710": "SEMICONDUCTOR",  # 이오테크닉스 — 레이저 장비
    "240810": "SEMICONDUCTOR",  # 원익QnC — 쿼츠/세라믹
    "108320": "SEMICONDUCTOR",  # LX세미콘 — DDI
    "357780": "SEMICONDUCTOR",  # Solus Advanced Materials — 반도체 소재
    "058470": "SEMICONDUCTOR",  # 리노공업 — 테스트소켓
    "036830": "SEMICONDUCTOR",  # 솔브레인 — 식각액·CMP
    "045290": "SEMICONDUCTOR",  # 상아프론테크 — 불소소재
    "094360": "SEMICONDUCTOR",  # 칩스앤미디어 — 비디오 IP core
    "036540": "SEMICONDUCTOR",  # SFA반도체 — 후공정 패키징
    "191410": "SEMICONDUCTOR",  # 에스앤에스텍 — 블랭크마스크
    "009150": "SEMICONDUCTOR",  # 삼성전기 — MLCC/패키지기판
    "096760": "SEMICONDUCTOR",  # 이녹스첨단소재 — PKG 핵심소재
    # "109520": 테크윙 — yfinance 없음, 제거
    # "045290": 상아프론테크 — yfinance 없음, 제거
    "019570": "SEMICONDUCTOR",  # 신성이엔지 — 클린룸 시스템

    # ── BATTERY ──────────────────────────────────────────────────────────────
    "373220": "BATTERY",        # LG에너지솔루션
    "086520": "BATTERY",        # 에코프로비엠 — 양극재
    "247540": "BATTERY",        # 에코프로 — 모회사
    "003670": "BATTERY",        # POSCO Future M
    "006400": "BATTERY",        # 삼성SDI
    "051910": "BATTERY",        # LG화학 — 분리막/배터리 원재료
    "361610": "BATTERY",        # SK IE Technology — 분리막
    "278470": "BATTERY",        # 에코프로HN — 전구체
    "298040": "BATTERY",        # 효성첨단소재 — 탄소섬유
    "009830": "BATTERY",        # 한화솔루션 — 태양광/경량소재
    "011790": "BATTERY",        # SKC — 동박 (전지용 구리박)
    "241710": "BATTERY",        # 코스모화학 — 황산코발트
    "093370": "BATTERY",        # 후성 — PVDF·배터리 전해질
    "047050": "BATTERY",        # 포스코인터내셔널 — 리튬 트레이딩

    # ── AI_PLATFORM ──────────────────────────────────────────────────────────
    "035420": "AI_PLATFORM",    # NAVER — 검색/AI
    "035720": "AI_PLATFORM",    # 카카오 — 메신저/플랫폼
    "181710": "AI_PLATFORM",    # NHN — 클라우드/결제
    "323410": "AI_PLATFORM",    # 카카오뱅크 — 인터넷은행
    "034220": "AI_PLATFORM",    # LG디스플레이 — OLED
    "012510": "AI_PLATFORM",    # 더존비즈온 — ERP/SaaS

    # ── ENERGY ───────────────────────────────────────────────────────────────
    "096770": "ENERGY",         # SK이노베이션 — 정유/배터리
    "010950": "ENERGY",         # S-Oil — 정유
    "267250": "ENERGY",         # HD현대 — 조선/에너지 지주
    "078930": "ENERGY",         # GS홀딩스 — 정유/건설
    "011200": "ENERGY",         # HMM — 해운
    "034730": "ENERGY",         # SK Inc. — SK그룹 지주
    "051600": "ENERGY",         # 한전산업 — 발전설비 서비스

    # ── BIO ──────────────────────────────────────────────────────────────────
    "068270": "BIO",            # 셀트리온 — 바이오시밀러
    "207940": "BIO",            # 삼성바이오로직스 — CDMO
    "326030": "BIO",            # SK바이오사이언스 — 백신
    "145020": "BIO",            # 휴젤 — 보툴리눔
    "196170": "BIO",            # 알테오젠 — 피하주사 플랫폼
    "000100": "BIO",            # 유한양행 — 신약개발
    "285130": "BIO",            # SK바이오팜 — CNS 신약
    "302440": "BIO",            # SK바이오사이언스 (IPO)
    "128940": "BIO",            # 한미약품 — 신약
    "214150": "BIO",            # 클래시스 — 의료미용기기 HIFU
    "204480": "BIO",            # 에이치엘비 — 항암신약
    "069620": "BIO",            # 대웅제약 — 신약·보툴리눔
    "137310": "BIO",            # 에스디바이오센서 — 체외진단
    "041830": "BIO",            # 인바디 — 체성분분석기
    "319400": "BIO",            # 현대바이오 — 항바이러스 신약
    "086820": "BIO",            # 바이넥스 — CDMO
    "200130": "BIO",            # 콜마비앤에이치 — 건강기능식품
    "039200": "BIO",            # 오스템임플란트 — 치과임플란트
    "298380": "BIO",            # 에이비엘바이오 — ADC 항암
    "214370": "BIO",            # 케어젠 — 보툴리눔·성장인자
    "086900": "BIO",            # 메디톡스 — 보툴리눔 경쟁주
    # "051760": 엔케이맥스 — yfinance 없음(상폐?), 제거
    "226950": "BIO",            # 올릭스 — siRNA 신약
    "084110": "BIO",            # 휴온스 — 점안액·CDMO
    "140410": "BIO",            # 메지온 — FDA 희귀신약
    "096530": "BIO",            # 씨젠 — 분자진단 PCR
    "064850": "BIO",            # 레이언스 — 디지털 X-ray 의료기기

    # ── FINANCE ──────────────────────────────────────────────────────────────
    "105560": "FINANCE",        # KB금융
    "055550": "FINANCE",        # 신한지주
    "086790": "FINANCE",        # 하나금융지주
    "316140": "FINANCE",        # 우리금융지주
    "032830": "FINANCE",        # 삼성생명 — 생명보험
    "180640": "FINANCE",        # 한진칼 — 항공지주
    "377300": "FINANCE",        # 카카오페이 — 핀테크
    "006800": "FINANCE",        # 미래에셋증권
    "016360": "FINANCE",        # 삼성증권
    "005940": "FINANCE",        # NH투자증권
    "024110": "FINANCE",        # 기업은행(IBK)
    "138040": "FINANCE",        # 메리츠금융지주
    "000810": "FINANCE",        # 삼성화재 — 손해보험 1위
    "071050": "FINANCE",        # 한국금융지주 — 한국투자증권
    "003540": "FINANCE",        # 대신증권

    # ── DEFENSE ──────────────────────────────────────────────────────────────
    "012450": "DEFENSE",        # 한화에어로스페이스
    "047810": "DEFENSE",        # 한국항공우주(KAI)
    "082740": "DEFENSE",        # 한화시스템
    "000880": "DEFENSE",        # 한화 — 방산 지주
    "042660": "DEFENSE",        # 한화오션 — 잠수함
    "009540": "DEFENSE",        # HD한국조선해양
    "010140": "DEFENSE",        # 삼성중공업
    "329180": "DEFENSE",        # HD현대중공업
    "064350": "DEFENSE",        # 현대로템 — K2전차
    "272210": "DEFENSE",        # 한화정밀기계
    "003490": "DEFENSE",        # 대한항공 — MRO
    "079550": "DEFENSE",        # LIG넥스원 — 유도무기

    # ── ENTERTAINMENT ────────────────────────────────────────────────────────
    "035900": "ENTERTAINMENT",  # JYP엔터테인먼트
    "352820": "ENTERTAINMENT",  # 하이브
    "122870": "ENTERTAINMENT",  # YG엔터테인먼트
    "041510": "ENTERTAINMENT",  # SM엔터테인먼트
    "035760": "ENTERTAINMENT",  # CJ ENM — OTT/콘텐츠
    "253450": "ENTERTAINMENT",  # 스튜디오드래곤 — K-드라마
    "036420": "ENTERTAINMENT",  # SBS — 지상파 방송
    "214680": "ENTERTAINMENT",  # 인크로스 — 디지털 광고
    "043200": "ENTERTAINMENT",  # 파라다이스 — 카지노·호텔·레저

    # ── AUTOMOBILE ───────────────────────────────────────────────────────────
    "005380": "AUTOMOBILE",     # 현대차
    "000270": "AUTOMOBILE",     # 기아
    "012330": "AUTOMOBILE",     # 현대모비스
    "086280": "AUTOMOBILE",     # 현대글로비스 — 물류
    "064960": "AUTOMOBILE",     # S&T모티브 — 전동화 부품
    "023810": "AUTOMOBILE",     # 인지컨트롤스 — EV 부품
    "204320": "AUTOMOBILE",     # 만도 — ADAS
    "048410": "AUTOMOBILE",     # 현대오토에버 — 차량 OS
    # "068400": SK렌터카 — yfinance 없음(상폐), 제거

    # ── SHIPBUILDING ─────────────────────────────────────────────────────────
    "267260": "SHIPBUILDING",   # HD현대일렉트릭 — 전력기기/변압기
    # "010620": 현대미포조선 — yfinance 없음(코드변경?), 제거
    "000120": "SHIPBUILDING",   # CJ대한통운 — 물류·해운

    # ── SOFTWARE ─────────────────────────────────────────────────────────────
    "259960": "SOFTWARE",       # 크래프톤 (PUBG)
    "112040": "SOFTWARE",       # 위메이드 — P2E
    "036570": "SOFTWARE",       # NCSoft
    "263750": "SOFTWARE",       # 펄어비스
    "067160": "SOFTWARE",       # 한빛소프트
    "251270": "SOFTWARE",       # 넷마블
    "293490": "SOFTWARE",       # 카카오게임즈
    "288330": "SOFTWARE",       # 바이브컴퍼니 — AI SaaS
    "095660": "SOFTWARE",       # 네오위즈
    "030520": "SOFTWARE",       # 한글과컴퓨터
    "053800": "SOFTWARE",       # 안랩 — 사이버보안
    "076080": "SOFTWARE",       # 웹젠
    "194480": "SOFTWARE",       # 데브시스터즈
    "108860": "SOFTWARE",       # 셀바스AI
    "078340": "SOFTWARE",       # 컴투스홀딩스 — 모바일게임 글로벌
    "067000": "SOFTWARE",       # 조이시티 — 모바일 전략게임
    "060250": "SOFTWARE",       # NHN한국사이버결제 — 결제 플랫폼

    # ── REIT ─────────────────────────────────────────────────────────────────
    "088980": "REIT",           # 맥쿼리인프라
    "365550": "REIT",           # ESR켄달스퀘어리츠
    "348950": "REIT",           # 제이알글로벌리츠
    "293940": "REIT",           # 신한알파리츠
    "330590": "REIT",           # 롯데리츠
    "395400": "REIT",           # SK리츠 — 통신탑/데이터센터
    "432430": "REIT",           # 한화리츠

    # ── UTILITIES ────────────────────────────────────────────────────────────
    "015760": "UTILITIES",      # 한국전력(KEPCO)
    "036460": "UTILITIES",      # 한국가스공사
    "071320": "UTILITIES",      # 한국지역난방공사
    "052690": "UTILITIES",      # 한전기술
    "034020": "UTILITIES",      # 두산에너빌리티 — 원전 기자재
    "030200": "UTILITIES",      # KT — 통신
    "017670": "UTILITIES",      # SK텔레콤
    "032640": "UTILITIES",      # LG유플러스
    "009450": "UTILITIES",      # 한전KPS — 발전설비 정비
    "010120": "UTILITIES",      # LS ELECTRIC — 스마트그리드·전력기기

    # ── CONSUMER_STAPLES ─────────────────────────────────────────────────────
    "097950": "CONSUMER_STAPLES",  # CJ제일제당
    "007310": "CONSUMER_STAPLES",  # 오뚜기
    "033780": "CONSUMER_STAPLES",  # KT&G
    "023530": "CONSUMER_STAPLES",  # 롯데쇼핑
    "139480": "CONSUMER_STAPLES",  # 이마트
    "004370": "CONSUMER_STAPLES",  # 농심 — 라면
    "003230": "CONSUMER_STAPLES",  # 삼양식품 — 불닭볶음면
    "002690": "CONSUMER_STAPLES",  # 동아쏘시오홀딩스
    "004990": "CONSUMER_STAPLES",  # 롯데지주
    "271560": "CONSUMER_STAPLES",  # 오리온
    "039130": "CONSUMER_STAPLES",  # 하나투어 — 여행
    "090430": "CONSUMER_STAPLES",  # 아모레퍼시픽 — 화장품
    "192820": "CONSUMER_STAPLES",  # 코스맥스 — 화장품 OEM
    "069960": "CONSUMER_STAPLES",  # 현대백화점 — 백화점·면세
    "007070": "CONSUMER_STAPLES",  # GS리테일 — GS25 편의점
    "005610": "CONSUMER_STAPLES",  # SPC삼립 — 식품

    # ── ROBOT_AI_HW ──────────────────────────────────────────────────────────
    "277810": "ROBOT_AI_HW",    # 레인보우로보틱스 — 협동로봇
    "454910": "ROBOT_AI_HW",    # 두산로보틱스
    "090350": "ROBOT_AI_HW",    # 뉴로메카 — 협동로봇 SW
    "348210": "ROBOT_AI_HW",    # HD현대로보틱스
    "131890": "ROBOT_AI_HW",    # 테스나 — 반도체 테스트 장비
    "305090": "ROBOT_AI_HW",    # 마이크로디지탈
    "336570": "ROBOT_AI_HW",    # 원텍 — 의료미용 AI 레이저
    # "114120": 엠플러스 — yfinance 없음, 제거
    # "019670": 싸이맥스 — yfinance 없음, 제거
    "049950": "ROBOT_AI_HW",    # 미래컴퍼니 — 수술로봇
    "112610": "ROBOT_AI_HW",    # 씨에스베어링 — 로봇 감속기

    # ── MATERIALS ────────────────────────────────────────────────────────────
    "011170": "MATERIALS",      # 롯데케미칼 — 석유화학
    "004020": "MATERIALS",      # 현대제철 — 전기로 철강
    "002380": "MATERIALS",      # KCC — 도료·건자재·실리콘
    "010060": "MATERIALS",      # OCI홀딩스 — 폴리실리콘
    "004000": "MATERIALS",      # 롯데정밀화학 — 특수화학
    "005490": "MATERIALS",      # POSCO홀딩스 — 철강 대장
    "010130": "MATERIALS",      # 고려아연 — 비철금속·희소금속

    # ── CONSTRUCTION ─────────────────────────────────────────────────────────
    "028260": "CONSTRUCTION",   # 삼성물산 — 건설·상사
    "000720": "CONSTRUCTION",   # 현대건설
    "047040": "CONSTRUCTION",   # 대우건설
    "006360": "CONSTRUCTION",   # GS건설
    "012630": "CONSTRUCTION",   # HDC현대산업개발 — 아이파크

}

# ── EmotionalAI 신규 신호 토글 (기본 ON, 문제 시 False로 개별 비활성화) ────
EMOTIONAL_RETAIL_CAPITULATION_ENABLED = True   # 개인 투매 역발상 LONG
EMOTIONAL_NEWS_SHOCK_ENABLED          = True   # 장전 호재성 공시 시초가 반응
EMOTIONAL_SHORT_SQUEEZE_ENABLED       = True   # KIS FHPST04830000 ssts_vol_rlim(공매도거래량비중%) 사용
EMOTIONAL_NEUTRAL_REWEIGHT_ENABLED    = True   # 중립장 US감성↓ 국내수급↑ 재가중

# ── EmotionalAI Environmental Regime (P1, 2026-05-15) ─────────────────────
# Classifier for global emotional regime based on macro env signals.
# When ENABLED=0, classifier returns "NEUTRAL" always (no-op).
EMOTIONAL_ENV_REGIME_ENABLED       = int(os.getenv("EMOTIONAL_ENV_REGIME_ENABLED", "1"))
EMOTIONAL_ENV_VIX_EXTREME          = float(os.getenv("EMOTIONAL_ENV_VIX_EXTREME", "30.0"))
EMOTIONAL_ENV_VIX_FEAR             = float(os.getenv("EMOTIONAL_ENV_VIX_FEAR", "25.0"))
EMOTIONAL_ENV_VIX_GREED            = float(os.getenv("EMOTIONAL_ENV_VIX_GREED", "15.0"))
EMOTIONAL_ENV_USDKRW_EXTREME       = float(os.getenv("EMOTIONAL_ENV_USDKRW_EXTREME", "1475.0"))
EMOTIONAL_ENV_USDKRW_FEAR          = float(os.getenv("EMOTIONAL_ENV_USDKRW_FEAR", "1450.0"))
EMOTIONAL_ENV_USDKRW_GREED         = float(os.getenv("EMOTIONAL_ENV_USDKRW_GREED", "1380.0"))
EMOTIONAL_ENV_VIX_SHOCK_DELTA      = float(os.getenv("EMOTIONAL_ENV_VIX_SHOCK_DELTA", "5.0"))
# Adjustments by regime
EMOTIONAL_ENV_FEAR_CONF_MULT       = float(os.getenv("EMOTIONAL_ENV_FEAR_CONF_MULT", "0.7"))
EMOTIONAL_ENV_FEAR_SIZE_MULT       = float(os.getenv("EMOTIONAL_ENV_FEAR_SIZE_MULT", "0.6"))

# ── P3: Yen carry unwind veto (2026-05-15) ────────────────────────────────
EMOTIONAL_YEN_CARRY_VETO_ENABLED   = int(os.getenv("EMOTIONAL_YEN_CARRY_VETO_ENABLED", "1"))
EMOTIONAL_YEN_CARRY_THRESHOLD      = float(os.getenv("EMOTIONAL_YEN_CARRY_THRESHOLD", "-0.01"))  # USDJPY ≤ -1% → veto
EMOTIONAL_YEN_CARRY_SCORE_MULT     = float(os.getenv("EMOTIONAL_YEN_CARRY_SCORE_MULT", "0.5"))   # score × 0.5

# ── P3: FOMC calendar veto (2026-05-15) ──────────────────────────────────
EMOTIONAL_FOMC_VETO_ENABLED        = int(os.getenv("EMOTIONAL_FOMC_VETO_ENABLED", "1"))
EMOTIONAL_FOMC_SCORE_MULT          = float(os.getenv("EMOTIONAL_FOMC_SCORE_MULT", "0.9"))  # mild — confidence dampener only

# ── P4-alt: Market breadth retail/foreign flow proxy (2026-05-15) ────────
EMOTIONAL_FLOW_BREADTH_ENABLED     = int(os.getenv("EMOTIONAL_FLOW_BREADTH_ENABLED", "1"))
EMOTIONAL_FLOW_BULLISH_RETAIL_THR  = float(os.getenv("EMOTIONAL_FLOW_BULLISH_RETAIL_THR", "-0.003"))  # retail selling 0.3% of mcap
EMOTIONAL_FLOW_BULLISH_FOREIGN_THR = float(os.getenv("EMOTIONAL_FLOW_BULLISH_FOREIGN_THR", "0.0"))    # foreign positive
EMOTIONAL_FLOW_BEARISH_RETAIL_THR  = float(os.getenv("EMOTIONAL_FLOW_BEARISH_RETAIL_THR", "0.003"))   # retail buying 0.3%
EMOTIONAL_FLOW_BEARISH_FOREIGN_THR = float(os.getenv("EMOTIONAL_FLOW_BEARISH_FOREIGN_THR", "0.0"))    # foreign negative
EMOTIONAL_FLOW_BULLISH_BOOST       = float(os.getenv("EMOTIONAL_FLOW_BULLISH_BOOST", "1.05"))  # score ×1.05
EMOTIONAL_FLOW_BEARISH_DAMPEN      = float(os.getenv("EMOTIONAL_FLOW_BEARISH_DAMPEN", "0.95")) # score ×0.95

# ── SwingAI 신규 신호 토글 ────────────────────────────────────────────────
SWING_BOLLINGER_REBOUND_ENABLED       = True   # 볼린저 하단 반등 2-5일 스윙
SWING_PEAD_ENABLED                    = True   # 어닝 서프라이즈 드리프트 15일
SWING_52W_HIGH_ENABLED                = True   # 52주 신고가 — 정밀 필터 적용 (RSI≥72 + vol≥2x)
SWING_MA20_BOUNCE_ENABLED             = False  # P1 비활성: v4 9개월 WR=20% (BULL 11%, BEAR 17%, SIDEWAYS 31%) — 전 레짐 최하위
SWING_INST_PERSISTENT_BUY_ENABLED     = True   # 기관 2일 연속 순매수 +12보너스
SWING_MACRO_RECAL_ENABLED             = True   # macro_s 재보정 + RS 컴포넌트
SWING_BEAR_INVERSE_ENABLED            = False  # 하락장 인버스ETF 진입 (False=비활성 — 장기추세 전략과 불일치)
SWING_DONCHIAN_20D_ENABLED            = True   # Donchian 20일 채널 돌파 보너스 (T14, SIDEWAYS 전용 +6pts)
SWING_RSI_DIVERGENCE_ENABLED          = True   # RSI 강세 다이버전스 보너스 (T13, SIDEWAYS 전용)
SWING_SIDEWAYS_WR_GATES_ENABLED       = True   # SIDEWAYS 저거래량 게이트 (gidx 0.55-0.68 + vol<1.5x → block)
SWING_KOSPI_REGIME_ENABLED            = True   # 미국BULL+KOSPI횡보 → SIDEWAYS 재분류 (gidx≥0.68 but |KOSPI_20d|<3%)
SWING_KOSPI_SIDEWAYS_THRESHOLD        = 0.03   # KOSPI 20일 수익률 ±3% 이내 = 횡보 판정
SWING_NR7_BREAKOUT_ENABLED            = False  # P3 롤백: NR7 재비활성화 (신규진입 손실)

# ── P2 검증 게이트 (v4 9개월 분석 기반 — 2026-05-08 라운드테이블) ─────────────
# StatisticalAI: consec_down P2 롤백 — mean-reversion 핵심 진입 101건 차단, -140K KRW 악화
STAT_CONSEC_DOWN_GATE_ENABLED         = False
# StatisticalAI: change_pct<4% gate P2 롤백 — BULL 레짐 -92K KRW, mean-reversion 본성과 충돌
STAT_CHANGE_PCT_GATE_ENABLED          = False
STAT_CHANGE_PCT_MIN                   = 4.0   # % 기준
# StatisticalAI: rule_score 상한선 — P2 롤백 (-229K KRW 악화, 고스코어도 mean-reversion 유효)
# 2026-05-11 Gate70 검증: 차단 신호 대체 효과로 순영향 거의 0 → 비활성화 유지
STAT_RULE_SCORE_UPPER_GATE_ENABLED    = False
STAT_RULE_SCORE_MAX                   = 70.0
# HunterAI: EOD vol 임계값 1.5× → 3.0× (CLAUDE.md 원래 스펙 복원)
HUNTER_EOD_VOL_THRESHOLD              = 2.0  # 2026-05-12: ML 메타게이트 도입으로 3.0→2.0 완화
# HunterAI: 연속하락≥1 진입 차단
HUNTER_CONSEC_DOWN_GATE_ENABLED       = True
SWING_TIGHT_BASE_BREAKOUT_ENABLED     = False  # 5일 tight base 돌파 — 9개월 검증 -3.29% 회귀 → 기각

# --- HunterAI Breakout Quality Filters (Codex Priority #1+#3, 2026-05-15) ---
# Close-Location Veto (Priority #3): 상투봉 진입 방지
SWING_HUNTER_CLOSE_LOC_MIN: float = float(
    os.getenv("SWING_HUNTER_CLOSE_LOC_MIN", "0.65")
)
SWING_HUNTER_UPPER_WICK_MAX: float = float(
    os.getenv("SWING_HUNTER_UPPER_WICK_MAX", "0.35")
)
# Breakout Quality Score (Priority #1): composite vol+close+dist
SWING_HUNTER_BQ_ENABLED: bool = (
    os.getenv("SWING_HUNTER_BQ_ENABLED", "1") == "1"
)
SWING_HUNTER_BQ_MIN_SCORE: float = float(
    os.getenv("SWING_HUNTER_BQ_MIN_SCORE", "35.0")
)

# --- EmotionalAI Retail Chase Trap Filter (Codex Priority #1, 2026-05-15) ---
# 개인 추격매수 트랩 차단: retail_pressure 과열 + 외인/기관 미참여 + 당일 강한 +
EMO_RETAIL_CHASE_TRAP_ENABLED: bool = (
    os.getenv("EMO_RETAIL_CHASE_TRAP_ENABLED", "1") == "1"
)
EMO_RETAIL_PRESSURE_MAX: float = float(
    os.getenv("EMO_RETAIL_PRESSURE_MAX", "0.005")
)
EMO_RETAIL_CHASE_CHG_MIN: float = float(
    os.getenv("EMO_RETAIL_CHASE_CHG_MIN", "0.05")
)

# --- EmotionalAI Inst Alignment Upgrade + Gap Reaction Filter (Codex Priority #2+#3, 2026-05-15) ---
# #2: 인스티튜셔널 보너스 축소 임계값 (retail_pressure 기반)
EMO_INST_BONUS_RETAIL_PARTIAL: float = float(
    os.getenv("EMO_INST_BONUS_RETAIL_PARTIAL", "0.001")  # 0.1%
)
EMO_INST_BONUS_RETAIL_FULL_BLOCK: float = float(
    os.getenv("EMO_INST_BONUS_RETAIL_FULL_BLOCK", "0.003")  # 0.3%
)
EMO_INST_BONUS_PARTIAL_PT: float = float(
    os.getenv("EMO_INST_BONUS_PARTIAL_PT", "4.0")
)

# #3: Gap Reaction Filter
EMO_GAP_REACTION_FILTER_ENABLED: bool = (
    os.getenv("EMO_GAP_REACTION_FILTER_ENABLED", "1") == "1"
)
EMO_GAP_REACTION_GAP_MIN: float = float(
    os.getenv("EMO_GAP_REACTION_GAP_MIN", "0.03")  # 갭 +3% 이상
)

# --- EmotionalAI Williams %R Capitulation Reinforcement (P27a, 2026-05-19) ---
# Optional evidence boost inside RETAIL_CAPITULATION_CONTRARIAN.
# Williams %R <= threshold → score 72→76, confidence 0.75→0.78 (additive only).
EMOTIONAL_WILLIAMS_CAPITULATION_ENABLED: bool = True  # P27a (2026-05-19)
EMOTIONAL_WILLIAMS_THRESHOLD_KOSPI: float = -80.0
EMOTIONAL_WILLIAMS_THRESHOLD_KOSDAQ: float = -85.0

# --- EmotionalAI Psychological Capitulation Fallback (P27e, 2026-05-19) ---
# Fires when RETAIL_CAPITULATION_CONTRARIAN conditions 1-4 all fail.
# Williams %R mandatory; VR/PSY12/BB provide additional evidence count.
EMOTIONAL_PSYCHOLOGICAL_FALLBACK_ENABLED: bool = True
EMOTIONAL_PSY12_THRESHOLD: float = 25.0
EMOTIONAL_VR_THRESHOLD: float = 70.0
EMOTIONAL_BB_PERIOD: int = 20
EMOTIONAL_BB_K: float = 2.0

# --- StatisticalAI Regime-conditional ML threshold (Codex Priority #2, 2026-05-15) ---
# 현재 STAT_ML_META_THRESHOLD=0.40 고정값을 레짐별로 분리
STAT_ML_REGIME_THRESHOLD_ENABLED: bool = (
    os.getenv("STAT_ML_REGIME_THRESHOLD_ENABLED", "1") == "1"
)
STAT_ML_THRESHOLD_RISK_OFF: float = float(
    os.getenv("STAT_ML_THRESHOLD_RISK_OFF", "0.55")
)
STAT_ML_THRESHOLD_RISK_ON: float = float(
    os.getenv("STAT_ML_THRESHOLD_RISK_ON", "0.36")
)
STAT_ML_THRESHOLD_NEUTRAL: float = float(
    os.getenv("STAT_ML_THRESHOLD_NEUTRAL", "0.42")
)

# --- EmotionalAI SURVIVAL_PICK capitulation ranking bonus (P28, 2026-05-19) ---
# Williams %R / PSY12 / VR bonus added to raw_score for candidate ranking only.
# Normalized score (70.0) and all downstream logic are unaffected.
EMO_SURVIVAL_CAP_RANKING_ENABLED: bool = False  # P28 (2026-05-19) REJECTED: -100K, capitulation 가설 한국 시장 미적용

# --- EmotionalAI EMOTIONAL_OVERSOLD bonus (P29 B, 2026-05-19) ---
# score_with_breakdown 정상 경로 마지막 단계에서 Williams%R<=-85 + PSY/VR 충족 시 raw bonus.
# BULL(gidx>=0.75) 발동 안 함. Williams 필수. 최대 +15pt.
EMO_OVERSOLD_BONUS_ENABLED: bool = False  # P29 B (2026-05-19) 0 fire noise, strict condition 동시충족 미발생

# --- EmotionalAI Williams %R early profit lock (P30 C, 2026-05-19) ---
# +5% 이상 이익 도달 후 intraday Williams %R >= -10 (peak) 시 즉시 익절.
# 목표: RR 1:2 향상, winners peak capture.
EMO_WILLIAMS_EXIT_ENABLED: bool = True  # P30 C
EMO_WILLIAMS_EXIT_PROFIT_MIN_PCT: float = 6.0  # P79 (2026-05-21): 5.0→6.0 → RR 2.17 채택 (P80 7.0 SIDEWAYS cascading)
EMO_WILLIAMS_EXIT_REJECTION_REQUIRED: bool = False  # P31b (2026-05-19) — rejection 요건 너무 strict, P30C 유지

# --- EmotionalAI 큰 winner trail 타이트닝 (P32, 2026-05-19) ---
# high_watermark/entry >= threshold% 도달 후 trail -5% → -3% 타이트닝
# Goal: 큰 winners profit 더 많이 보존
EMO_BIG_WINNER_TIGHTEN_ENABLED: bool = True
EMO_BIG_WINNER_TIGHTEN_THRESHOLD_PCT: float = 7.0  # P47 (2026-05-20) loosen 시도 REJECT
EMO_BIG_WINNER_TIGHTEN_TRAIL_PCT: float = 3.0  # P32 default (tighten)

# --- EmotionalAI Pre-EOD Small Profit Lock (P33, 2026-05-19) ---
# 14:50 KST 이후 small profit (0 < pnl < +5%) 즉시 익절. drift-to-flat 방지.
EMO_PRE_EOD_LOCK_ENABLED: bool = False  # P33/P34 REJECTED — RR 1.46→1.23 회귀 (사용자 RR 우선)
EMO_PRE_EOD_LOCK_HOUR: int = 14
EMO_PRE_EOD_LOCK_MIN: int = 50
EMO_PRE_EOD_LOCK_MAX_PCT: float = 3.0  # P34 (2026-05-19) 5.0 → 3.0 strict (RR 보존)

# --- EmotionalAI ATR gap-down filter (P36, 2026-05-19) ---
# ATR_EXTREME 차단 임계값 (normal). is_decoupling은 별도 0.10 유지.
# 0.07 → 0.05: gap-down -5%+ 손실 회피, avg_loss 줄여 RR 향상 시도.
EMO_ATR_MAX_NORMAL: float = 0.07  # P48 (2026-05-20) loosen 0.10 시도 = noise

# --- EmotionalAI AFTERNOON 진입 활성화 (P49, 2026-05-20) ---
# 사용자 (다) 구조 변경 승인. EmotionalAI 일 2건 (MORNING+AFTERNOON) 가능.
EMO_ALLOW_AFTERNOON: bool = False  # P49 시도 — AFTERNOON entries 안 늘었음 (stale 알파). revert.

# --- EmotionalAI GREED_PULLBACK bonus (P37, 2026-05-19) ---
# 강세장(gidx>=0.55) + 군중탐욕(PSY12>=65) + 단기 눌림목(close/SMA20∈[0.98,1.02]) + 참여(vol_ratio>=1.0)
# = FOMO 추격 진입 (감성 정당성). +8pt 가산 (raw cap 100).
EMO_GREED_PULLBACK_ENABLED: bool = True

# --- EmotionalAI 다중 진입 옵션 (P38, 2026-05-19) ---
# MORNING 전액 단일 진입 → top-K 후보에 capital 분할 (default 1 = 기존 동작)
# K=2: 점수 상위 2종목에 50/50 split. 구조적 entries 확대 lever.
EMO_DAILY_PICK_K: int = 1  # P38 (2026-05-19) K=2 시도 = noise (SURVIVAL_PICK 경로 제외돼서 발동 안 함)


# --- HunterAI MORNING TP (P39, 2026-05-19) ---
# 표준 MOMENTUM_BREAKOUT 45분 타임컷 경로 TP 3.0% → 5.0% (avg_win 확대 / RR 향상)
HUNTER_MORNING_TP_PCT: float = 3.0  # P39 (2026-05-19) 5.0 시도 = noise (-509 KRW)

# --- EmotionalAI OBV divergence SURVIVAL_PICK ranking (P40, 2026-05-19) ---
# 가격 5일 하락 + OBV 5일 상승 = 스마트머니 매집. P28 Williams (한국시장 reverse) 대체.
EMO_SURVIVAL_OBV_RANKING_ENABLED: bool = True  # P42 (2026-05-19) BEAR-only OBV bonus 시도

# --- EmotionalAI BEAR SURVIVAL 다중 진입 (P46, 2026-05-20) ---
# BEAR(gidx<0.55) 일자 SURVIVAL_PICK 2위 후보도 진입. P42 OBV ranking 위에 작동.
EMO_SURVIVAL_BEAR_MULTI_ENABLED: bool = False  # P46 REJECT — BEAR RR 2.10 향상이지만 BULL cascading 6 extra entries → 전체 -2.7K

# --- EmotionalAI max hold days (P50, 2026-05-20) ---
# 1 (default) = 기존 당일 EOD 강제청산. >1 = 최대 N거래일 hold (TIME_CUT 비활성).
# SL/TP/Trailing 은 여전히 작동. N일 초과 시 _check_emotional_exits() 가 강제청산.
EMO_MAX_HOLD_DAYS: int = 3  # P67 (2026-05-21) 사용자 요청 5→3일 단축

# --- EmotionalAI 거래대금 비율 SURVIVAL_PICK bonus (P51, 2026-05-20) ---
# tv_ratio = 오늘거래대금 / 20일평균. >2.0 → +5pt, >3.0 → +8pt. Gemini Top 2 추천.
EMO_SURVIVAL_TV_RATIO_ENABLED: bool = True

# --- EmotionalAI 외인기관 3일 누적 SURVIVAL bonus (P55, 2026-05-20) ---
# Gemini Top 3 — 외인+기관 3일 누적/시총 > 0.5% → +10pt, > 0.2% → +5pt.
EMO_SURVIVAL_FOREIGN_3D_ENABLED: bool = False  # P55 REJECT — RR 1.92 향상이지만 system -133K cascading

# --- EmotionalAI 3자 동시 매수 합의 (P62, 2026-05-20) ---
# Gemini Top 1 — 외인+기관+개인 모두 net 매수 → +12pt, 모두 매도 → -10pt.
# BEAR-only (P42 패턴, cascading 방지). 학술 (Yoon 2020 IJFS, arXiv 2601.11602).
EMO_SURVIVAL_HERDING_CONSENSUS_ENABLED: bool = False  # P62 REJECT — SIDEWAYS cascading -15K

# --- EmotionalAI 처분효과 EXIT 게이트 (P65, 2026-05-21) ---
# D+3~D+5 hold + retail net_sell 점유율 > 55% → 조기 청산 (손실 누적 방어)
EMO_DISPOSITION_EXIT_ENABLED: bool = True

# --- EmotionalAI 다중 sizing modulator (P66, 2026-05-21) ---
# Risk-off (KOSPI 5d<-3% → x0.85) + NDX overnight (SEMI/AI +2% → x1.15, -2% → x0.85)
EMO_SIZING_MODULATORS_ENABLED: bool = True

# --- EmotionalAI BEAR MICRO_ENTRY full alloc (P59, 2026-05-20) ---
# P19r BEAR 0.2× slash 유지 → 5-day hold + OBV BEAR quality 위에서 BEAR full alloc 재시도.
EMO_BEAR_MICRO_FULL_ALLOC: bool = False  # P59 REJECT — RR 1.91 향상이지만 KRW -3K, PF 1.89→1.72 회귀
