"""
오늘 (또는 지정 날짜)의 전체 스냅샷을 수집·저장.

백테스트 시 과거 데이터가 없으면 중립값/static fallback으로 대체되는 항목들:
  1. us_sentiment_YYYY-MM-DD.json   ← MacroLoader (15개 US ETF + NQ=F/VIX 블렌딩)
  2. kr_sentiment_YYYY-MM-DD.json   ← MacroLoader (global_index, 15개 KR 섹터 점수)
  3. naver_universe_YYYY-MM-DD.json ← DynamicUniverseBuilder (live: 네이버 크롤, 과거: static UNIVERSE)
  4. ohlcv/YYYY-MM-DD/{ticker}.json ← DataLoader.build_for_tickers() (전 유니버스 일봉)
  5. ohlcv/YYYY-MM-DD/^KS11.json    ← yfinance (StatisticalAI/HunterAI KOSPI RS 게이트용)
  6. daily_bars/YYYY-MM-DD/{ticker}.1m.pkl  ← yfinance 1m봉 (ExecutionSimulator TWAP용)
  7. fundamental/YYYY-MM-DD/fundamental_YYYY-MM-DD.json ← pykrx/Naver (PER/PBR/EPS/BPS/DIV)
     * yfinance 제공 기간: 1m≤7일 / 5m·30m≤60일 / 1h≤730일
     * 오늘 수집 시 7일 이내이므로 1m봉 확보 가능 (이후엔 5m으로 강등)

섹터 시스템 (15개 US ETF → KR 섹터 직접 매핑):
  Tier 1 (12): SOXX→SEMICONDUCTOR  XLK→AI_PLATFORM   ARKK→BATTERY
               XLE→ENERGY          XLF→FINANCE        XLV→BIO
               XLC→ENTERTAINMENT   XLY→AUTOMOBILE     ITA→DEFENSE
               VNQ→REIT            XLU→UTILITIES      XLP→CONSUMER_STAPLES
  Tier 2 (3):  IGV→SOFTWARE        ROBO→ROBOT_AI_HW   BDRY→SHIPBUILDING
  제외:        PLATFORM(해체·재분류), K_BEAUTY(US ETF 없음)
  국내전용:    INVERSE(인버스 ETF) → US 신호 없음, entry_sector_s=-1.0 ML sentinel

공식 (라이브/백테스트 동일):
  raw = 0.5 * etf_pct + 0.3 * nq_futures_pct - 0.2 * vix_change_pct
  score = clip((raw + 5.0) / 10.0, 0.0, 1.0)

사용:
  py _snapshot_today.py               # 오늘 날짜
  py _snapshot_today.py 2026-03-20    # 특정 날짜 (누락된 과거 스냅샷 보충)

산출물:
  data/snapshots/us_sentiment_{DATE}.json
  data/snapshots/kr_sentiment_{DATE}.json    (15개 섹터 점수 포함)
  data/snapshots/naver_universe_{DATE}.json  (live 모드만 실제 크롤)
  data/snapshots/ohlcv/{DATE}/{ticker}.json  (유니버스 전종목 일봉)
  data/snapshots/ohlcv/{DATE}/^KS11.json     (KOSPI 일봉)
  data/snapshots/daily_bars/{DATE}/{ticker}.1m.pkl  (장중 1m봉, 오늘만)
"""
import sys
import datetime
from pathlib import Path

# ── sys.path에 프로젝트 루트 추가 ────────────────────────────────────────────
_ROOT = Path(__file__).parent
sys.path.insert(0, str(_ROOT))

# ── 날짜 파싱 ─────────────────────────────────────────────────────────────────
if len(sys.argv) >= 2:
    target_date = datetime.date.fromisoformat(sys.argv[1])
else:
    target_date = datetime.date.today()

date_str = target_date.isoformat()
is_today = (target_date == datetime.date.today())

print(f"\n{'='*60}")
print(f"  스냅샷 수집: {date_str}  ({'오늘' if is_today else '과거 날짜 보충'})")
print(f"{'='*60}\n")

# ── BACKTEST_DATE 주입 ────────────────────────────────────────────────────────
# DataLoader / DynamicUniverseBuilder 는 settings.BACKTEST_DATE 로 날짜를 판단.
# 오늘 날짜면 None (라이브 모드), 과거 날짜면 설정.
import src.config.settings as _settings
import os as _os
if not is_today:
    _settings.BACKTEST_DATE = target_date
    _os.environ["BACKTEST_DATE"] = date_str
    print(f"[Config] BACKTEST_DATE = {target_date} (과거 보충 모드)")
else:
    _settings.BACKTEST_DATE = None
    if "BACKTEST_DATE" in _os.environ:
        del _os.environ["BACKTEST_DATE"]
    print(f"[Config] BACKTEST_DATE = None (라이브 모드)")

# ── Step 1: 매크로 스냅샷 (US/KR sentiment) ──────────────────────────────────
# 15개 ETF + NQ=F/VIX 블렌딩: raw = 0.5*etf + 0.3*nq - 0.2*vix
# 데이터 윈도우 10일: 주말·공휴일 포함 전일 종가 확보에 충분
print(f"\n[Step 1/6] 매크로 스냅샷 (15개 US ETF: SOXX/XLK/ARKK/XLE/XLF/XLV/XLC/XLY/ITA/VNQ/XLU/XLP/IGV/ROBO/BDRY + NQ=F/VIX)...")
_global_index = 0.6  # 다음 단계에서 실제값으로 교체
try:
    from src.data.macro_loader import prepare_backtest_macro
    _start = (target_date - datetime.timedelta(days=10)).isoformat()
    _end   = (target_date + datetime.timedelta(days=1)).isoformat()
    _loader = prepare_backtest_macro(_start, _end, kr_dates=[target_date])
    # 저장된 스냅샷에서 global_index 읽기 (Step 3 유니버스에 활용)
    try:
        _snap = _loader.get_for_kr_date(target_date)
        _global_index = _snap.global_index
        _etf_count = len([v for v in _snap.etf_changes.values() if v is not None])
        print(f"  ✓ us_sentiment_{date_str}.json  global_index={_global_index:.2f}  ETF={_etf_count}/15개")
        print(f"  ✓ kr_sentiment_{date_str}.json  섹터={len(_snap.sector_scores)}개 저장 완료")
    except Exception:
        print(f"  ✓ 저장 완료 (스냅샷 조회 실패 — fallback global_index={_global_index})")
except Exception as e:
    print(f"  [WARN] 매크로 수집 실패 (중립값 fallback): {e}")

# ── Step 2: KOSPI (^KS11) OHLCV ──────────────────────────────────────────────
print(f"\n[Step 2/6] KOSPI ^KS11 OHLCV...")
try:
    import yfinance as _yf
    import pandas as _pd
    from src.data import snapshot_store as _ss

    if _ss.has_ohlcv(date_str, "^KS11"):
        print(f"  → 이미 존재, 스킵 (ohlcv/{date_str}/^KS11.json)")
    else:
        _ks = _yf.download(
            "^KS11",
            start=(target_date - datetime.timedelta(days=10)).isoformat(),
            end=(target_date + datetime.timedelta(days=1)).isoformat(),
            interval="1d",
            progress=False,
        )
        if _ks is not None and not _ks.empty:
            # MultiIndex 컬럼 평탄화 (yfinance가 ('Close', '^KS11') 형태로 반환)
            if isinstance(_ks.columns, _pd.MultiIndex):
                _ks.columns = [c[0].lower() for c in _ks.columns]
            else:
                _ks = _ks.rename(columns=str.lower)
            _ss.save_ohlcv(date_str, "^KS11", _ks)
            _last2 = _ks.iloc[-2:]["close"].tolist() if len(_ks) >= 2 else []
            print(f"  ✓ ^KS11 {len(_ks)}봉 저장 완료  최근종가: {_last2}")
        else:
            print(f"  [WARN] ^KS11 데이터 없음 (yfinance 반환값 없음)")
except Exception as e:
    print(f"  [WARN] ^KS11 수집 실패: {e}")

# ── Step 3: 동적 유니버스 ────────────────────────────────────────────────────
# Static fallback: korea_universe.UNIVERSE (15섹터, PLATFORM·K_BEAUTY 제거)
print(f"\n[Step 3/6] 유니버스 수집 (Naver Finance)...")
universe_tickers: list = []
try:
    from src.data import snapshot_store as _ss
    # 이미 저장된 경우 로드
    _existing_univ = _ss.load_naver_universe(date_str)
    if _existing_univ is not None:
        universe_tickers = _existing_univ.get("tickers", [])
        print(f"  → 기존 스냅샷 존재 ({len(universe_tickers)}종목), 스킵")
    else:
        from src.data.dynamic_universe import DynamicUniverseBuilder
        universe_tickers = DynamicUniverseBuilder().build(global_index=_global_index)
        if universe_tickers:
            _ss.save_naver_universe(date_str, universe_tickers, {"count": len(universe_tickers), "global_index": _global_index})
            print(f"  ✓ 유니버스 {len(universe_tickers)}종목 수집 및 스냅샷 저장 완료")
        if not is_today:
            print(f"  [INFO] 과거 날짜 — static UNIVERSE fallback 기반 스냅샷 생성")
except Exception as e:
    print(f"  [WARN] 유니버스 수집 실패: {e}")
    # static UNIVERSE 최후 fallback (15섹터, PLATFORM/K_BEAUTY 없음)
    try:
        from src.data.loaders.korea_universe import UNIVERSE
        for _tickers in UNIVERSE.values():
            universe_tickers.extend(_tickers)
        universe_tickers = list(dict.fromkeys(universe_tickers))
        print(f"  → static fallback: {len(universe_tickers)}종목 (15섹터)")
    except Exception as e2:
        print(f"  [ERROR] static fallback도 실패: {e2}")

# ── Step 3.5: DB 보유 포지션 종목 강제 포함 ──────────────────────────────────
# 유니버스가 축소되어 보유 중인 종목이 탈락하면 SELL 시 bar 없음 → BacktestDataError 발생.
# 보유 포지션 종목은 유니버스 여부와 무관하게 스냅샷 수집 대상에 포함한다.
try:
    from src.data.database_manager import db_manager as _dbm
    _held_tickers: set = set()
    for _ai in ["EmotionalAI", "StatisticalAI", "SwingAI", "HunterAI"]:
        for _tk, _, _ in _dbm.load_positions(_ai):
            _held_tickers.add(_tk)
    _missing_from_univ = _held_tickers - set(universe_tickers)
    if _missing_from_univ:
        universe_tickers = list(dict.fromkeys(universe_tickers + list(_missing_from_univ)))
        print(f"  ✓ DB 보유 포지션 {len(_missing_from_univ)}종목 추가 "
              f"({', '.join(sorted(_missing_from_univ))}) — 유니버스 탈락 방어")
    elif _held_tickers:
        print(f"  → DB 보유 포지션 {len(_held_tickers)}종목 이미 유니버스 포함")
except Exception as _e_held:
    print(f"  [WARN] DB 보유 포지션 확인 실패 (무시): {_e_held}")

# ── Step 4: 종목별 일봉 OHLCV ────────────────────────────────────────────────
print(f"\n[Step 4/6] 종목별 일봉 OHLCV ({len(universe_tickers)}종목)...")
_market_data: dict = {}  # Step 5 불량 종목 제외용 (예외 시에도 항상 정의 보장)
if universe_tickers:
    try:
        from src.data.loaders.krx_loader import DataLoader
        _dl = DataLoader()
        _market_data = _dl.build_for_tickers(universe_tickers)
        ok_cnt   = sum(1 for v in _market_data.values() if v is not None and not v.empty)
        fail_cnt = len(universe_tickers) - ok_cnt
        print(f"  ✓ 성공 {ok_cnt}종목 / 실패 {fail_cnt}종목")

        # ── 실패 종목 BadTickerCache 자동 등록 (신규상장/상장폐지 방어) ─────────
        # DataLoader 내부 _bad_cache 에 등록된 permanent 실패 항목을
        # 라이브 캐시 파일에도 반영하여 다음 _run_date.py 실행 시 재시도 낭비 방지.
        if fail_cnt > 0 and _dl._bad_cache:
            import json as _json, time as _time
            _bc_path = _ROOT / "data" / "bad_tickers_cache.json"
            _bc_path.parent.mkdir(parents=True, exist_ok=True)
            _existing_bc: dict = {}
            if _bc_path.exists():
                try:
                    _existing_bc = _json.loads(_bc_path.read_text(encoding="utf-8"))
                except Exception:
                    pass
            _new_perm = {k: v for k, v in _dl._bad_cache.items() if not v.get("transient")}
            if _new_perm:
                _existing_bc.update(_new_perm)
                _bc_path.write_text(_json.dumps(_existing_bc, indent=2), encoding="utf-8")
                print(f"  → {len(_new_perm)}개 실패 종목 BadTickerCache 등록 (7일): {list(_new_perm.keys())[:5]}")
    except Exception as e:
        print(f"  [WARN] OHLCV 일괄 수집 실패: {e}")
else:
    print("  [SKIP] 유니버스 없음")

# Step 4 실패 종목 수집 (Step 5에서 제외용)
# DataLoader는 실패 종목 key 자체를 result에 넣지 않으므로 집합 차이로 계산
_step4_failed: set = set(universe_tickers) - set(_market_data.keys())

# ── Step 5: 장중봉 pkl 캐시 (ExecutionSimulator TWAP용) ──────────────────────
# 수집 대상: dynamic universe ∪ static UNIVERSE
# → DynamicUniverseBuilder는 Naver 실시간 상위 종목(≈80개 non-overlap),
#   Pipeline은 static UNIVERSE(~117개)를 기준으로 매매하므로 반드시 합집합 사용.
try:
    from src.data.loaders.korea_universe import UNIVERSE as _STATIC_UNIVERSE
    _static_tickers: list = []
    for _st in _STATIC_UNIVERSE.values():
        _static_tickers.extend(_st)
    _bars_tickers = list(dict.fromkeys(universe_tickers + _static_tickers))
except Exception:
    _bars_tickers = universe_tickers

# ── Step 5 사전 필터: Step4 실패 + 영구 불량 + IPO 유예 종목 제외 ─────────────
# Step 4에서 이미 실패 판정된 종목을 yfinance에 다시 요청하지 않도록 사전 제거.
# bad_tickers_cache.json(영구 상폐 추정)과 new_ipo_cache.json(신규상장 60일 유예)도 제외.
import json as _json5, time as _time5
_bc5_path = _ROOT / "data" / "bad_tickers_cache.json"
_perm_bad5: set = set()
if _bc5_path.exists():
    try:
        _bc5 = _json5.loads(_bc5_path.read_text(encoding="utf-8"))
        _perm_bad5 = {k.replace(".KS", "") for k, v in _bc5.items()
                      if not v.get("transient") and _time5.time() - v.get("ts", 0) < 7 * 86400}
    except Exception:
        pass
_ipo5_path = _ROOT / "data" / "new_ipo_cache.json"
_ipo_quarantine5: set = set()
if _ipo5_path.exists():
    try:
        _ipo5 = _json5.loads(_ipo5_path.read_text(encoding="utf-8"))
        _ipo_quarantine5 = {k.replace(".KS", "") for k, v in _ipo5.items()
                            if _time5.time() - v.get("ts", 0) < 60 * 86400}
    except Exception:
        pass
_excluded5 = set(_bars_tickers) & (_step4_failed | _perm_bad5 | _ipo_quarantine5)
if _excluded5:
    _bars_tickers = [t for t in _bars_tickers if t not in _excluded5]
    print(f"\n  [Filter] Step5 사전 제외 {len(_excluded5)}종목 "
          f"(Step4실패:{len(_step4_failed & _excluded5)}, "
          f"영구불량:{len(_perm_bad5 & _excluded5)}, "
          f"IPO유예:{len(_ipo_quarantine5 & _excluded5)})")

# 인터벌 결정: execution_simulator._fetch_backtest_intraday_bars() 와 동일 로직
#   실행일 기준 ≤7일 → 1m / ≤30일 → 5m / ≤60일 → 30m / ≤730일 → 1h / >730일 → 스킵
# yfinance 1h 한계 = 730일. 초과 시 Step 5 전체 스킵.
# ※ 일봉(일봉 OHLCV)은 Step 4에서 이미 수집됨 (ohlcv/{DATE}/{ticker}.json).
#   ExecutionSimulator Option B가 Step 4 일봉을 TWAP 프록시로 사용하므로 1d pkl 불필요.
#   1d yfinance 다운로드도 동일하게 hang 발생 — Step 5 스킵이 정답.
_days_ago = (datetime.date.today() - target_date).days
if _days_ago <= 7:
    _intraday_interval = "1m"
elif _days_ago <= 30:
    _intraday_interval = "5m"
elif _days_ago <= 60:
    _intraday_interval = "30m"
elif _days_ago <= 730:
    _intraday_interval = "1h"
else:
    _intraday_interval = None  # 730일 초과 → Step 5 스킵 (일봉은 Step 4에서 확보)

_bars_dir = _ROOT / "data" / "snapshots" / "daily_bars" / date_str

# ── 730일 초과: Step 5 전체 스킵 ─────────────────────────────────────────────
if _intraday_interval is None:
    print(f"\n[Step 5/6] 장중봉 스킵 — {_days_ago}일 전 날짜 (yfinance 제공 한계 초과)")
    print(f"  → Step 4 일봉(ohlcv/{date_str}/) 을 ExecutionSimulator Option B 로 사용")
    _bars_tickers = []
    _intraday_interval = "1h"  # 이후 _INTERVAL_RANK 참조 오류 방지

# ── 인터벌 품질 순위: 낮은 rank = 더 정밀 ────────────────────────────────────
_INTERVAL_RANK = {"1m": 0, "5m": 1, "30m": 2, "1h": 3}
_best_rank = _INTERVAL_RANK[_intraday_interval]
# ── 인터벌 강등 fallback 체인 (빈 결과 시 순서대로 시도) ─────────────────────
_INTERVAL_FALLBACK = {
    "1m":  ["5m", "30m", "1h"],
    "5m":  ["30m", "1h"],
    "30m": ["1h"],
    "1h":  [],
}

# ── 종목별 다운로드 필요 여부 판정 ───────────────────────────────────────────
_need_download: list = []
_upgrade_cnt   = 0
_skip_cnt      = 0

if _bars_tickers:
    _bars_dir.mkdir(parents=True, exist_ok=True)
    for _t in _bars_tickers:
        _best_pkl = _bars_dir / f"{_t}.{_intraday_interval}.pkl"
        if _best_pkl.exists():
            _skip_cnt += 1
            continue
        _has_lower = any(
            (_bars_dir / f"{_t}.{iv}.pkl").exists()
            for iv, rank in _INTERVAL_RANK.items()
            if rank > _best_rank
        )
        if _has_lower:
            _upgrade_cnt += 1
        _need_download.append(_t)

print(f"\n[Step 5/6] 장중봉 pkl 캐시 ({_intraday_interval}, {len(_bars_tickers)}종목 = dynamic∪static)...")
print(f"  이미 {_intraday_interval} 보유: {_skip_cnt}  업그레이드: {_upgrade_cnt}  신규: {len(_need_download) - _upgrade_cnt}")

if not _bars_tickers:
    print("  [SKIP] 유니버스 없음")
elif not _need_download:
    print(f"  → 전종목 {_intraday_interval} pkl 존재, 스킵")
else:
    print(f"  다운로드 대상: {len(_need_download)}종목...")
    try:
        import yfinance as _yf_intra
        import pandas as _pd_intra

        _yf_need = [t if "." in t else f"{t}.KS" for t in _need_download]
        _ok_intra   = 0
        _fail_intra = 0

        # ── 배치 다운로드 (N개 → 1회) ────────────────────────────────────────
        _raw_all = None
        try:
            _raw_all = _yf_intra.download(
                _yf_need,
                start=date_str,
                end=(target_date + datetime.timedelta(days=1)).isoformat(),
                interval=_intraday_interval,
                auto_adjust=False,
                progress=False,
                actions=False,
                group_by="ticker",
                threads=False,
                repair=False,
                ignore_tz=True,
                timeout=60,
            )
        except TypeError:
            print("  [ERR] yfinance TypeError (relativedelta bug) - 장중봉 배치 수집 중단")
            _raw_all = None
        except Exception as _be:
            print(f"  [WARN] 배치 다운로드 실패, 개별 재시도 예정: {_be}")

        for ticker, yf_ticker in zip(_need_download, _yf_need):
            try:
                raw = None
                _used_interval = _intraday_interval  # 실제 저장 파일명에 사용

                # 1) 배치 결과에서 추출
                if _raw_all is not None and not _raw_all.empty:
                    if isinstance(_raw_all.columns, _pd_intra.MultiIndex):
                        try:
                            raw = _raw_all[yf_ticker].dropna(how="all")
                        except KeyError:
                            raw = None
                    else:
                        raw = _raw_all if len(_yf_need) == 1 else None

                # 2) 배치 실패 → 동일 인터벌 개별 재시도 (auto_adjust=False)
                if raw is None or raw.empty:
                    raw = _yf_intra.download(
                        yf_ticker,
                        start=date_str,
                        end=(target_date + datetime.timedelta(days=1)).isoformat(),
                        interval=_intraday_interval,
                        auto_adjust=False,
                        progress=False,
                        repair=False,
                        ignore_tz=True,
                        timeout=20,
                    )
                    if raw is not None and isinstance(raw.columns, _pd_intra.MultiIndex):
                        raw = raw.droplevel(1, axis=1)

                # 3) .KS 실패 → KOSDAQ 소형주 .KQ 접미사 재시도
                if (raw is None or raw.empty) and yf_ticker.endswith(".KS"):
                    _kq_ticker = yf_ticker[:-3] + ".KQ"
                    try:
                        raw = _yf_intra.download(
                            _kq_ticker,
                            start=date_str,
                            end=(target_date + datetime.timedelta(days=1)).isoformat(),
                            interval=_intraday_interval,
                            auto_adjust=False,
                            progress=False,
                            repair=False,
                            ignore_tz=True,
                            timeout=20,
                        )
                        if raw is not None and isinstance(raw.columns, _pd_intra.MultiIndex):
                            raw = raw.droplevel(1, axis=1)
                        if raw is not None and not raw.empty:
                            print(f"    {ticker}: .KS 실패 → .KQ 성공")
                            # .KQ로 진짜 데이터 확보 → synthetic.1m.pkl 있으면 삭제
                            _syn_stale = _bars_dir / f"{ticker}.synthetic.1m.pkl"
                            if _syn_stale.exists():
                                _syn_stale.unlink()
                    except Exception:
                        raw = None

                # 4) 여전히 실패 → 인터벌 강등 fallback 체인 (1m→5m→30m→1h)
                if raw is None or raw.empty:
                    for _fallback_iv in _INTERVAL_FALLBACK.get(_intraday_interval, []):
                        try:
                            raw = _yf_intra.download(
                                yf_ticker,
                                start=date_str,
                                end=(target_date + datetime.timedelta(days=1)).isoformat(),
                                interval=_fallback_iv,
                                auto_adjust=False,
                                progress=False,
                                repair=False,
                                ignore_tz=True,
                                timeout=20,
                            )
                            if raw is not None and isinstance(raw.columns, _pd_intra.MultiIndex):
                                raw = raw.droplevel(1, axis=1)
                            if raw is not None and not raw.empty:
                                _used_interval = _fallback_iv
                                break
                        except Exception:
                            raw = None

                if raw is None or raw.empty:
                    _fail_intra += 1
                    continue

                raw.columns = [c.lower() for c in raw.columns]

                # tz-aware → KST tz-naive
                raw.index = _pd_intra.to_datetime(raw.index)
                if hasattr(raw.index, "tz") and raw.index.tz is not None:
                    raw.index = raw.index.tz_convert("Asia/Seoul").tz_localize(None)

                # KRX 거래 시간 필터 09:00~15:30
                try:
                    raw = raw.between_time("09:00", "15:30")
                except Exception:
                    pass

                if raw.empty:
                    _fail_intra += 1
                    continue

                for col in ("open", "high", "low", "close", "volume"):
                    if col not in raw.columns:
                        raw[col] = raw.get("close", raw.iloc[:, 0])

                _pkl_path = _bars_dir / f"{ticker}.{_used_interval}.pkl"
                raw[["open", "high", "low", "close", "volume"]].to_pickle(_pkl_path)
                _ok_intra += 1

            except Exception:
                _fail_intra += 1

        print(f"  ✓ 성공 {_ok_intra}종목 / 실패 {_fail_intra}종목")
        print(f"  저장: data/snapshots/daily_bars/{date_str}/{{ticker}}.{_intraday_interval}.pkl")
    except Exception as e:
        print(f"  [WARN] 장중봉 수집 실패: {e}")

# ── Step 5.5: investor_flow 수급 수집 ────────────────────────────────────────
print(f"\n[Step 5.5/9] 수급 (investor_flow) 수집 — Naver Finance...")
try:
    from src.data import snapshot_store as _ss55
    if _ss55.load_investor_flow(date_str):
        print(f"  → investor_flow/{date_str}/ 이미 존재, 스킵")
    else:
        from src.data.investor_flow_loader import investor_flow_loader as _ifl
        _flow_tickers = universe_tickers or []
        _flow_result = _ifl.load_for_date(date_str, tickers=_flow_tickers, use_cache=False)
        if _flow_result:
            print(f"  ✓ investor_flow/{date_str}/ — {len(_flow_result)}종목 저장")
        else:
            print(f"  [WARN] investor_flow/{date_str}/: 데이터 없음 (휴장일 또는 수집 실패)")
except Exception as _e55:
    print(f"  [WARN] investor_flow 수집 실패 (무시): {_e55}")

# ── Step 5.6: VIX (VKOSPI) 수집 ──────────────────────────────────────────────
print(f"\n[Step 5.6/9] VIX (VKOSPI) 수집...")
try:
    from src.data.vix_loader import load_vix_for_date as _lvix
    _vix_val = _lvix(date_str)
    print(f"  ✓ vix/{date_str}/ — VKOSPI={_vix_val:.2f}")
except Exception as _e56:
    print(f"  [WARN] VIX 수집 실패 (무시): {_e56}")

# ── Step 5.7: 공매도(shorting) 스냅샷 수집 — KIS OpenAPI ─────────────────────
# data.krx.co.kr (pykrx) 방식은 2026-04 이후 서버 IP 차단으로 폐기.
# KIS API FHPST04830000 (ssts_vol_rlim, 공매도 거래량 비중%)으로 대체.
print(f"\n[Step 5.7/9] 공매도 잔고 (shorting) 수집 — KIS API...")
try:
    import os as _os, requests as _req, time as _time
    from src.data.shorting_loader import _snap_path as _sh_path, _save as _save_sh
    from src.data.loaders.korea_universe import UNIVERSE as _UNI

    if _sh_path(date_str).exists():
        print(f"  → shorting/{date_str}/ 이미 존재, 스킵")
    else:
        _KIS_BASE = "https://openapi.koreainvestment.com:9443"
        _APP_KEY  = _os.getenv("KOR_INVEST_APPKEY", "")
        _APP_SEC  = _os.getenv("KOR_INVEST_SECKEY", "")
        if not _APP_KEY or not _APP_SEC:
            raise RuntimeError("KOR_INVEST_APPKEY / KOR_INVEST_SECKEY 미설정")

        # 토큰 발급
        _tok_r = _req.post(
            f"{_KIS_BASE}/oauth2/tokenP",
            headers={"Content-Type": "application/json"},
            json={"grant_type": "client_credentials", "appkey": _APP_KEY, "appsecret": _APP_SEC},
            timeout=10,
        )
        _access_token = _tok_r.json()["access_token"]

        _H = {
            "Content-Type": "application/json",
            "authorization": f"Bearer {_access_token}",
            "appkey": _APP_KEY,
            "appsecret": _APP_SEC,
            "tr_id": "FHPST04830000",
        }

        _exclude = {"252670", "252710", "233740", "122630", "114800", "123310", "251340"}
        _tickers = [t for t in dict.fromkeys(t for ts in _UNI.values() for t in ts)
                    if t not in _exclude]

        _compact = date_str.replace("-", "")
        _sh_data: dict = {}
        for _tk in _tickers:
            try:
                _r = _req.get(
                    f"{_KIS_BASE}/uapi/domestic-stock/v1/quotations/daily-short-sale",
                    headers=_H,
                    params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": _tk,
                            "FID_INPUT_DATE_1": _compact, "FID_INPUT_DATE_2": _compact},
                    timeout=10,
                )
                _body = _r.json()
                if _body.get("rt_cd") == "0":
                    _rows = _body.get("output2") or []
                    if isinstance(_rows, dict):
                        _rows = [_rows]
                    for _row in _rows:
                        if _row.get("stck_bsop_date", "") == _compact:
                            try:
                                _sh_data[_tk] = {
                                    "shorting_ratio": float(_row.get("ssts_vol_rlim", 0) or 0),
                                    "shorting_balance": 0,
                                    "listed_shares": 0,
                                }
                            except (ValueError, TypeError):
                                pass
            except Exception:
                pass
            _time.sleep(0.07)

        if _sh_data:
            _save_sh(date_str, _sh_data)
            print(f"  ✓ shorting/{date_str}/ — {len(_sh_data)}종목 저장 (KIS)")
        else:
            print(f"  [WARN] shorting/{date_str}/ — KIS 데이터 없음 (휴장일 또는 API 오류)")
except Exception as _e57:
    print(f"  [WARN] shorting 수집 실패 (무시): {_e57}")

# ── Step 5.8: 펀더멘털 스냅샷 수집 ──────────────────────────────────────────────
# load_fundamentals()가 스냅샷 유무를 판단 후 자동 저장.
# pykrx(data.krx.co.kr) IP 차단 → Naver Finance fallback 사용.
print(f"\n[Step 5.8/9] 펀더멘털 (PER/PBR/EPS/BPS/DIV) 수집...")
try:
    from pathlib import Path as _Path58
    _fund_snap = _ROOT / "data" / "snapshots" / "fundamental" / date_str / f"fundamental_{date_str}.json"
    if _fund_snap.exists():
        import json as _json58
        _fund_cnt = len(_json58.loads(_fund_snap.read_text(encoding="utf-8")))
        print(f"  → fundamental/{date_str}/ 이미 존재 ({_fund_cnt}종목), 스킵")
    else:
        from src.data.fundamental_cache import load_fundamentals as _load_fund
        _fund_data = _load_fund(date_str)
        if _fund_data:
            _per_ok = sum(1 for v in _fund_data.values() if v.get("per", -1) > 0)
            print(f"  ✓ fundamental/{date_str}/ — {len(_fund_data)}종목 저장 (PER확보: {_per_ok}종목)")
        else:
            print(f"  [WARN] fundamental/{date_str}/: 데이터 없음 (휴장일 또는 수집 실패)")
except Exception as _e58:
    print(f"  [WARN] fundamental 수집 실패 (무시): {_e58}")

# ── Step 6: 완료 요약 ─────────────────────────────────────────────────────────
print(f"\n[Step 6/9] 저장 위치 확인...")
_snap_base = _ROOT / "data" / "snapshots"
_items = [
    (f"us_sentiment/{date_str}/us_sentiment_{date_str}.json",   f"us_sentiment/{date_str}/"),
    (f"kr_sentiment/{date_str}/kr_sentiment_{date_str}.json",   f"kr_sentiment/{date_str}/"),
    (f"naver_universe/{date_str}/naver_universe_{date_str}.json", f"naver_universe/{date_str}/"),
    (f"ohlcv/{date_str}/^KS11.json",                            f"ohlcv/{date_str}/"),
]
for _item, _display in _items:
    _p = _snap_base / _item
    _status = "✓" if _p.exists() else "✗ (없음)"
    print(f"  {_status}  {_display}")

_ohlcv_dir = _snap_base / "ohlcv" / date_str
if _ohlcv_dir.exists():
    _ohlcv_cnt = len(list(_ohlcv_dir.glob("*.json")))
    print(f"  ✓  ohlcv/{date_str}/ — {_ohlcv_cnt}개 파일")
else:
    print(f"  ✗  ohlcv/{date_str}/ — 없음")

_bars_dir2 = _ROOT / "data" / "snapshots" / "daily_bars" / date_str
if _bars_dir2.exists():
    _pkl_cnt = len(list(_bars_dir2.glob("*.pkl")))
    print(f"  ✓  daily_bars/{date_str}/ — {_pkl_cnt}개 pkl ({_intraday_interval}봉)")
else:
    print(f"  ✗  daily_bars/{date_str}/ — 없음")

_iflow_dir = _ROOT / "data" / "snapshots" / "investor_flow" / date_str
_iflow_file = _iflow_dir / f"investor_flow_{date_str}.json"
if _iflow_file.exists():
    print(f"  ✓  investor_flow/{date_str}/")
else:
    print(f"  ✗  investor_flow/{date_str}/ — 없음")

_vix_file = _ROOT / "data" / "snapshots" / "vix" / date_str / f"vix_{date_str}.json"
if _vix_file.exists():
    print(f"  ✓  vix/{date_str}/")
else:
    print(f"  ✗  vix/{date_str}/ — 없음")

_short_file = _ROOT / "data" / "snapshots" / "shorting" / date_str / f"shorting_{date_str}.json"
if _short_file.exists():
    import json as _json_sh
    _sh_cnt = len(_json_sh.loads(_short_file.read_text(encoding="utf-8")))
    print(f"  {'✓' if _sh_cnt else '✓(empty)'}  shorting/{date_str}/ — {_sh_cnt}종목")
else:
    print(f"  ✗  shorting/{date_str}/ — 없음")

_fund_file = _ROOT / "data" / "snapshots" / "fundamental" / date_str / f"fundamental_{date_str}.json"
if _fund_file.exists():
    import json as _json_fd
    _fd_cnt = len(_json_fd.loads(_fund_file.read_text(encoding="utf-8")))
    print(f"  ✓  fundamental/{date_str}/ — {_fd_cnt}종목")
else:
    print(f"  ✗  fundamental/{date_str}/ — 없음")

print(f"\n{'='*60}")
print(f"  완료: {date_str} 스냅샷 수집")
print(f"  인터벌: {_intraday_interval}봉 (경과 {_days_ago}일)")
print(f"  섹터: 15개 US ETF 기반 (PLATFORM/K_BEAUTY 제거)")
print(f"  다음 배치 백테스트에서 중립값 fallback 없이 실제 데이터 사용 가능")
print(f"{'='*60}\n")

# ── Step 7: 시가총액 (yfinance fast_info.market_cap) ──────────────────────────
print(f"\n[Step 7/9] 시가총액 (yfinance fast_info, 전 유니버스)...")
try:
    import yfinance as _yf_mc
    from src.data import snapshot_store as _ss_mc
    from src.data.loaders.korea_universe import UNIVERSE as _UNI_MC

    # 전 유니버스 ticker 추출 (sector 별 합집합)
    _tickers_mc = []
    for _sector_tickers in _UNI_MC.values():
        _tickers_mc.extend(_sector_tickers)
    _tickers_mc = list(dict.fromkeys(_tickers_mc))  # 중복 제거

    _mc_dict = {}
    _failed = 0
    for _t in _tickers_mc:
        try:
            _yft = _yf_mc.Ticker(f"{_t}.KS")
            _mc = getattr(_yft.fast_info, "market_cap", None)
            if _mc is None or _mc <= 0:
                # KOSDAQ fallback
                _yft = _yf_mc.Ticker(f"{_t}.KQ")
                _mc = getattr(_yft.fast_info, "market_cap", None)
            if _mc and _mc > 0:
                _mc_dict[_t] = int(_mc)
            else:
                _failed += 1
        except Exception:
            _failed += 1

    if _mc_dict:
        _ss_mc.save_market_cap(date_str, _mc_dict)
        print(f"  ✓ market_cap_{date_str}.json  수집 {len(_mc_dict)}/{len(_tickers_mc)}종목  실패={_failed}")
    else:
        print(f"  [WARN] 시가총액 수집 결과 없음")
except Exception as e:
    print(f"  [WARN] 시가총액 수집 실패: {e}")

# ── 강제 종료 — pykrx ThreadPoolExecutor 배경 스레드가 non-daemon이므로
# 모든 유용한 작업 완료 후 Python 인터프리터가 스레드 종료를 무한 대기하는 문제 방지.
# sys.stdout.flush() → 버퍼링된 출력 먼저 보장
# os._exit(0): 즉시 종료 (atexit/finalizer 건너뜀, 배경 스레드 강제 kill)
import sys as _sys, os as _os
_sys.stdout.flush()
_sys.stderr.flush()
_os._exit(0)
