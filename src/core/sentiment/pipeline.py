"""
[Integration - Sentiment Pipeline]

Runs the full US sentiment pipeline ONCE per cycle and exposes
the precomputed GlobalMarketContext to all consumers.

Phase 0  : USMarketCrawler        -> raw JSON  (global_us_market_snapshot.json)
Phase 1a : USSentimentScorer      -> global_index + ETF multipliers
Phase 1b : USSectorSentimentEngine -> US sector scores (0-1)
Phase 2a : USKRBridge             -> KR sector multipliers
Phase 2b : KoreaSectorMapper       -> KR sector scores (0-1)
Phase 3  : KoreaMarketUniverse    -> tradable universe

Caching contract:
  ┌───────────────────────────────────────────────────────────────────────┐
  │ Rule 1 — Snapshot gate (TASK 2)                                       │
  │   build_global_context() compares _cached_snapshot to today's date.  │
  │   Same trading day → return cached context. No rebuild.              │
  │   Day rollover → rebuild once, update cache.                         │
  ├───────────────────────────────────────────────────────────────────────┤
  │ Rule 2 — Anti-recursion guard (TASK 3)                               │
  │   _build_in_progress flag is set before the builder is called and    │
  │   cleared in a finally block.  Any re-entrant call returns the last  │
  │   valid cached context immediately with a WARNING log.               │
  ├───────────────────────────────────────────────────────────────────────┤
  │ Rule 3 — Cycle-build counter (TASK 1)                                │
  │   _cycle_build_count tracks how many actual builds happen per cycle. │
  │   Count > 1 means reset_cycle_state() was called multiple times or   │
  │   the builder was reached via an unexpected code path.  A CRITICAL   │
  │   log is emitted so the regression shows up immediately.             │
  ├───────────────────────────────────────────────────────────────────────┤
  │ Rule 4 — Fetch TTL (TASK 2 / crawl layer)                            │
  │   fetch_and_calculate_prep_session() skips re-crawl within           │
  │   _CACHE_TTL_SECONDS (10 min).                                       │
  └───────────────────────────────────────────────────────────────────────┘

Log policy (TASK 4):
  Exactly ONE "Building context..." log per actual build.
  Cache-hit path logs a single "Context cache hit" line.
  Both paths never duplicate sector-mapping or universe logs.
"""

import datetime
import logging
import threading
from typing import Dict, List, Optional

from src.data.live_crawler import USLiveCrawler
from src.core.sentiment.us_scorer import USSentimentScorer
from src.core.sentiment.us_kr_bridge import USKRBridge
from src.core.sentiment.us_sector_engine import USSectorSentimentEngine
from src.core.sentiment.korea_sector_mapper import KoreaSectorMapper

from src.utils.logger import setup_logger as _setup_logger
logger = _setup_logger("TradingEngine")

_CACHE_TTL_SECONDS = 600  # 10 minutes — skip US market re-crawl within this window


class SentimentPipelineEngine:
    """
    Orchestrates the full US -> KR sentiment translation pipeline.

    Correct usage (enforced by TradingScheduler):
        pipeline.reset_cycle_state()              # once per cycle
        pipeline.fetch_and_calculate_prep_session()
        ctx = pipeline.build_global_context()     # returns same object every call

    All AI strategy agents receive ctx via set_market_context(ctx).
    No strategy or ticker-level code should call build_global_context().
    """

    def __init__(self):
        self.crawler = USLiveCrawler()
        self.scorer = USSentimentScorer()
        self.bridge = USKRBridge()
        self.us_sector_engine = USSectorSentimentEngine()
        self.korea_mapper = KoreaSectorMapper()

        # ── Cached pipeline results ──────────────────────────────────────────────
        self.global_index: float = 1.0
        self.kr_sector_multipliers: Dict[str, float] = {}
        self.kr_sector_scores: Dict[str, float] = {}

        # ── Internal state ───────────────────────────────────────────────────────
        self._raw_data: dict = {}
        self._us_sector_scores: Dict[str, float] = {}  # reused by builder → skip Step 2
        self._recent_headlines: List[dict] = []        # scraped headlines for LLM grounding
        self._community_sentiment: float = 0.5         # Reddit/StockTwits VADER-lite score

        # Fetch TTL: time of last successful crawl
        self._fetch_timestamp: Optional[datetime.datetime] = None

        # Build cache (snapshot key + lock)
        self._build_lock = threading.Lock()
        self._cached_snapshot: Optional[str] = None   # e.g. "20260306"
        self._cached_context = None                    # Optional[GlobalMarketContext]

        # TASK 3: recursion guard
        self._build_in_progress: bool = False

        # TASK 1: per-cycle build counter — any value > 1 is a regression
        # _cycle_build_count  resets to 0 on each reset_cycle_state() call
        # _total_build_count  never resets — cumulative lifetime counter
        # Both are guarded; the lifetime counter catches the "reset defeats the guard"
        # scenario where reset_cycle_state() is called multiple times per cycle.
        self._cycle_build_count: int = 0
        self._total_build_count: int = 0   # never reset
        self._reset_call_count:  int = 0   # how many times reset was called

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    @staticmethod
    def _get_current_snapshot() -> str:
        """Current trading date as cache key (e.g. '20260306')."""
        return datetime.date.today().strftime("%Y%m%d")

    def reset_cycle_state(self) -> None:
        """
        Invalidate the cycle-level build cache so the next call to
        build_global_context() produces a fresh context.

        Called ONCE at the start of each new trading cycle by TradingScheduler.
        The fetch TTL is preserved — the crawler is not re-hit unnecessarily.

        Calling this multiple times in the same cycle causes extra rebuilds.
        _cycle_build_count detects that.  _reset_call_count detects the case
        where repeated resets defeat the cycle counter silently.
        """
        with self._build_lock:
            self._reset_call_count += 1
            if self._reset_call_count > 1:
                logger.warning(
                    f"[SentimentPipeline] reset_cycle_state() called "
                    f"{self._reset_call_count}x in this process lifetime.  "
                    f"If within a single cycle this defeats the build counter guard — "
                    f"each reset zeroes _cycle_build_count before the next build, "
                    f"so the CRITICAL for count>1 never fires.  "
                    f"Expected: exactly one reset per trading cycle."
                )
            self._cached_context = None
            self._cached_snapshot = None
            self._build_in_progress = False  # reset in case a previous build crashed
            self._cycle_build_count = 0
        logger.debug(
            f"[SentimentPipeline] Cycle state reset #{self._reset_call_count} "
            f"— context will rebuild next call."
        )

    def _is_fetch_cache_valid(self) -> bool:
        """True when the last crawl is younger than _CACHE_TTL_SECONDS."""
        if self._fetch_timestamp is None:
            return False
        age = (datetime.datetime.now() - self._fetch_timestamp).total_seconds()
        return age < _CACHE_TTL_SECONDS

    # ── Community sentiment scoring ────────────────────────────────────────────

    @staticmethod
    def _score_community_texts(texts: list) -> float:
        """
        VADER-lite keyword scoring — no external NLP dependency.

        영어 + 한국어 키워드를 모두 스캔한다.
        한국어는 부분 문자열 매칭(in), 영어는 단어 단위(split) 매칭.

        Returns:
            float in [0.0, 1.0] where >0.5 = bullish, <0.5 = bearish
        """
        _BULL_EN = frozenset({
            "bull", "moon", "squeeze", "buy", "long", "rally", "pump",
            "gains", "yolo", "ath", "calls", "upside", "breakout", "rocket",
            "surge", "rip", "run", "printing", "tendies", "undervalued",
        })
        _BEAR_EN = frozenset({
            "crash", "dump", "short", "puts", "bear", "sell", "rekt",
            "tank", "plunge", "falling", "collapse", "panic", "recession",
            "overvalued", "bubble", "correction", "bagholder", "bleeding",
        })
        # 한국어 경제 뉴스 키워드 (부분 문자열 매칭)
        _BULL_KR = (
            "상승", "급등", "강세", "반등", "돌파", "신고가", "호조",
            "회복", "증가", "확대", "흑자", "개선", "상향", "기대",
            "역대최고", "최고가", "매수", "긍정", "호재", "상장",
        )
        _BEAR_KR = (
            "하락", "급락", "약세", "폭락", "하향", "부진", "우려",
            "불안", "침체", "위기", "손실", "악화", "감소", "적자",
            "공포", "패닉", "하방", "매도", "부정", "악재", "경고",
        )
        if not texts:
            return 0.5

        bull, bear = 0, 0
        for t in texts:
            tl = t.lower()
            # 영어: 단어 단위
            words = tl.split()
            bull += sum(1 for w in words if w in _BULL_EN)
            bear += sum(1 for w in words if w in _BEAR_EN)
            # 한국어: 부분 문자열
            bull += sum(1 for kw in _BULL_KR if kw in t)
            bear += sum(1 for kw in _BEAR_KR if kw in t)

        total = bull + bear
        score = round(bull / total, 3) if total > 0 else 0.5
        return score

    @staticmethod
    def compute_composite_sentiment(
        qqq_pct:   float | None = None,
        vix_level: float | None = None,
        vix_pct:   float = 0.0,
        etf_pcts:  dict | None = None,
        en_texts:  list | None = None,
        kr_texts:  list | None = None,
    ) -> float:
        """
        전 소스 가중 복합 감성 점수 [0.0, 1.0].

        소스 (기본 가중치, 없는 소스는 제외 후 재정규화):
          qqq_pct   None이 아닐 때 : 0.35  (QQQ 당일 등락률 %)
          vix_level None이 아닐 때 : 0.20  (VIX 절대값 + 방향)
          etf_pcts  비어있지 않을 때: 0.15  (섹터 ETF 평균 등락률 %)
          en_texts  비어있지 않을 때: 0.15  (영어 커뮤니티/RSS VADER-lite)
          kr_texts  비어있지 않을 때: 0.15  (한국어 뉴스 VADER-lite)

        pct 단위는 percentage point (예: QQQ -2.6% → qqq_pct=-2.6).
        None 또는 빈 소스는 가중치 합산에서 제외되어 실제 데이터만 반영.
        """
        BASE_W: dict = {
            "qqq":     0.35,
            "vix":     0.20,
            "etf":     0.15,
            "en_text": 0.15,
            "kr_text": 0.15,
        }
        scores: dict = {}

        # QQQ pct → [0,1]:  -2% → 0.0,  0% → 0.5,  +2% → 1.0
        if qqq_pct is not None:
            scores["qqq"] = max(0.0, min(1.0, (qqq_pct + 2.0) / 4.0))

        # VIX: level score (VIX 15=저공포→1.0, VIX 40=고공포→0.0)
        #      + 방향 점수 (VIX 상승 = 베어리시)
        if vix_level is not None:
            _vl_s = max(0.0, min(1.0, 1.0 - (vix_level - 15.0) / 25.0))
            _vd_s = max(0.0, min(1.0, 0.5 - vix_pct / 20.0))
            scores["vix"] = round(0.6 * _vl_s + 0.4 * _vd_s, 4)

        # 섹터 ETF 평균 등락률 → QQQ와 동일 스케일
        if etf_pcts:
            _es = [max(0.0, min(1.0, (p + 2.0) / 4.0)) for p in etf_pcts.values()]
            if _es:
                scores["etf"] = sum(_es) / len(_es)

        # 영어 커뮤니티 VADER-lite
        if en_texts:
            scores["en_text"] = SentimentPipelineEngine._score_community_texts(en_texts)

        # 한국어 뉴스 VADER-lite
        if kr_texts:
            scores["kr_text"] = SentimentPipelineEngine._score_community_texts(kr_texts)

        total_w = sum(BASE_W[k] for k in scores)
        if total_w == 0.0:
            return 0.5
        composite = sum(scores[k] * BASE_W[k] for k in scores) / total_w
        return round(composite, 3)

    # ── Primary pipeline entry ─────────────────────────────────────────────────

    def fetch_and_calculate_prep_session(self) -> None:
        """
        Run Phases 0-2 on every call. Populates all cached fields.
        Must be called once before build_global_context().

        Cache-free by design: the Live Trading Reality Show requires fresh
        SentimentCrawler data every session so that drill_down_result always
        reflects the CURRENT trending ticker.  The old TTL gate has been
        removed — every MORNING and AFTERNOON session gets a live crawl.

        Backtest mode (BACKTEST_DATE 설정 시):
          · 실시간 크롤링 skip — 해당 날짜 스냅샷 로드 or 중립값 사용
          · 완료 후 스냅샷 저장 안 함 (백테스트 결과로 실데이터 덮어쓰기 방지)
        Live mode:
          · 크롤링 완료 후 today 날짜로 스냅샷 저장 (Method 1)
        """
        from src.config.settings import BACKTEST_DATE as _BD
        from src.data import snapshot_store as _ss
        import datetime as _dt

        _today_str = (_BD if _BD is not None else _dt.date.today()).isoformat()
        _is_backtest = _BD is not None

        if _is_backtest:
            logger.info("=" * 50)
            logger.info(f"[GlobalContext] 백테스트 모드 — {_today_str} 스냅샷 로드")
            logger.info("=" * 50)
            self._load_from_snapshot(_today_str, _ss)
            return

        try:
            logger.info("=" * 50)
            logger.info("[GlobalContext] Starting Pre-market US-KR Sentiment Bridge")
            logger.info("=" * 50)

            # Phase 0: Fetch US market snapshot
            snapshot = self.crawler.fetch_snapshot()
            if snapshot is not None:
                # Build raw_data dict from USSentimentSnapshot fields so that
                # USSectorSentimentEngine.calculate() and drill-down logic work unchanged.
                etf_changes = snapshot.etf_changes or {}
                # etf_changes values are decimal ratios (e.g. -0.026 = -2.6%).
                # NQ/VIX fields on snapshot are already in percentage (e.g. -2.6).
                # Convert ETF decimals → percentage so USSectorSentimentEngine
                # sees consistent units across all change_pct fields.
                self._raw_data = {
                    "indices": {
                        "NQ_FUTURES": {"change_pct": getattr(snapshot, "nasdaq_futures_pct", None)
                                       or getattr(snapshot, "nasdaq_change_pct", 0.0)},
                        "SPY_FUTURES": {"change_pct": getattr(snapshot, "sp500_futures_pct", None)
                                        or getattr(snapshot, "sp500_change_pct", 0.0)},
                        "VIX": {"change_pct": getattr(snapshot, "vix_change_pct", 0.0)},
                    },
                    "sectors": {
                        etf: {"change_pct": pct * 100}   # decimal → percentage
                        for etf, pct in etf_changes.items()
                    },
                    "headlines": [],
                    "drill_down_result": None,
                }
            else:
                logger.warning("[SentimentPipeline] fetch_snapshot() returned None — using empty raw data")
                self._raw_data = {"indices": {}, "sectors": {}, "headlines": [], "drill_down_result": None}

            # Phase 1a: Global sentiment index + ETF-level multipliers (scorer is neutered → (1.0, {}))
            us_global_idx, us_etf_mults = self.scorer.calculate()

            # Phase 2a: Bridge ETF multipliers -> KR sector multipliers
            self.global_index, self.kr_sector_multipliers = self.bridge.bridge(
                us_global_idx, us_etf_mults
            )

            # Phase 1b + 2b: sector scores (stored so builder can skip re-computation)
            self._us_sector_scores = self.us_sector_engine.calculate(self._raw_data)

            # Phase 4: Apply drill-down sentiment override to the discovered sector.
            # The drill_down_result is the ALPHA SIGNAL — community + news data for
            # the trending ticker.  It overrides the ETF-normalized score directly
            # (no blend) because ETF min-max normalization can produce misleading
            # 0.0/1.0 extremes that would dilute a genuine drill-down signal.
            # The full guarantee that drill-down becomes #1 is enforced in
            # GlobalContextBuilder.build() Step 2b; this phase writes the raw value
            # and boosts the KR sector multiplier so strategies score it higher too.
            drill_down = self._raw_data.get("drill_down_result")
            if drill_down and drill_down.get("final_score") is not None:
                us_sector   = drill_down.get("us_sector", "")
                kr_sector   = drill_down.get("kr_sector", us_sector)
                final_score = float(drill_down["final_score"])
                ticker      = drill_down.get("ticker", "?")
                if us_sector:
                    etf_score = self._us_sector_scores.get(us_sector)
                    # Direct override — do not dilute the alpha signal with an ETF blend
                    self._us_sector_scores[us_sector] = round(final_score, 4)
                    logger.info(
                        f"[SentimentPipeline] Phase 4 drill-down override — "
                        f"{us_sector}: ETF={etf_score if etf_score is None else f'{etf_score:.3f}'} "
                        f"→ DrillDown({ticker})={final_score:.3f} (direct override, no blend)"
                    )
                # Boost KR sector multiplier so strategies weight this sector higher
                if kr_sector:
                    boosted_mult = round(1.0 + final_score * 0.5, 4)
                    self.kr_sector_multipliers[kr_sector] = max(
                        self.kr_sector_multipliers.get(kr_sector, 1.0),
                        boosted_mult,
                    )
                    logger.info(
                        f"[SentimentPipeline] Phase 4 kr_multiplier boost — "
                        f"{kr_sector}: {boosted_mult:.3f} (ticker={ticker})"
                    )

            self.kr_sector_scores = self.korea_mapper.map(self._us_sector_scores)

            # Extract scraped headlines for downstream LLM grounding
            self._recent_headlines = self._raw_data.get("headlines", [])

            # ── Community sentiment: 복합 감성 점수 (QQQ + VIX + ETF + 커뮤니티) ──
            # EmotionalAI의 news_hype 인자에 ETF 가격 + 텍스트 VADER-lite 결합 점수 제공.
            try:
                from src.data.data_crawler import SentimentCrawler as _SC
                _crawler = _SC()
                # 영어 커뮤니티/RSS 수집
                _en_texts: list = []
                for _sub, _lim in [("wallstreetbets", 25), ("stocks", 15), ("investing", 10)]:
                    try:
                        _en_texts.extend(_crawler._fetch_reddit_hot_raw(_sub, limit=_lim))
                    except Exception:
                        pass
                try:
                    _en_texts.extend(_crawler._fetch_stocktwits_trending_raw(limit=30))
                except Exception:
                    pass
                # 한국어 뉴스: 오늘 날짜 기준 네이버 뉴스
                _kr_texts: list = []
                try:
                    _kr_texts = _crawler.fetch_naver_news_by_date(_today_str, max_items=30)
                except Exception:
                    pass
                # 시장 데이터: raw_data + snapshot에서 추출
                _qqq_pct   = self._raw_data.get("sectors", {}).get("QQQ", {}).get("change_pct")
                _vix_level = getattr(snapshot, "vix", None) if snapshot is not None else None
                _vix_pct   = getattr(snapshot, "vix_change_pct", 0.0) if snapshot is not None else 0.0
                _etf_pcts  = {
                    etf: info.get("change_pct", 0.0)
                    for etf, info in self._raw_data.get("sectors", {}).items()
                    if etf != "QQQ"
                } or None
                self._community_sentiment = self.compute_composite_sentiment(
                    qqq_pct   = _qqq_pct,
                    vix_level = _vix_level,
                    vix_pct   = _vix_pct,
                    etf_pcts  = _etf_pcts,
                    en_texts  = _en_texts or None,
                    kr_texts  = _kr_texts or None,
                )
                _mood = "bullish" if self._community_sentiment > 0.55 else "bearish" if self._community_sentiment < 0.45 else "neutral"
                logger.info(
                    f"[SentimentPipeline] Composite sentiment — "
                    f"QQQ={f'{_qqq_pct:+.2f}%' if _qqq_pct is not None else 'N/A'}, "
                    f"VIX={f'{_vix_level:.1f}({_vix_pct:+.1f}%)' if _vix_level is not None else 'N/A'}, "
                    f"ETFs={len(_etf_pcts or {})}, EN={len(_en_texts)}, KR={len(_kr_texts)} → "
                    f"score={self._community_sentiment:.3f} ({_mood})"
                )
            except Exception as _e:
                # Network failure → fall back to global_index proxy
                _gi = self.global_index
                self._community_sentiment = round(max(0.0, min(1.0, (_gi - 0.8) / 0.4)), 3)
                logger.warning(
                    f"[SentimentPipeline] Composite sentiment failed ({_e}) — "
                    f"falling back to global_index proxy: {self._community_sentiment:.3f}"
                )

            self._fetch_timestamp = datetime.datetime.now()
            logger.info(
                f"[SentimentPipeline] Fetch complete — "
                f"GlobalIndex={self.global_index:.3f}, "
                f"Sectors={len(self.kr_sector_scores)}, "
                f"Headlines={len(self._recent_headlines)}, "
                f"CommunitySentiment={self._community_sentiment:.3f}"
            )

            # ── Method 1: 라이브 실행 시 날짜별 스냅샷 저장 ──────────────────
            try:
                from src.data import snapshot_store as _ss
                _ss.save_kr_sentiment(
                    _today_str,
                    self.global_index,
                    self.kr_sector_scores,
                    self.kr_sector_multipliers,
                    self._community_sentiment,
                )
                logger.debug(f"[SnapshotStore] KR 감성 스냅샷 저장 완료 → {_today_str}")
            except Exception as _se:
                logger.warning(f"[SnapshotStore] 저장 실패(무시): {_se}")

        except Exception as e:
            logger.error(f"[SentimentPipeline] Pipeline fetch failed: {e}")
            self.global_index = 1.0
            self.kr_sector_multipliers = {}
            self.kr_sector_scores = {}
            self._raw_data = {}
            self._us_sector_scores = {}
            self._recent_headlines = []

    # ── Backtest snapshot loader ───────────────────────────────────────────────

    def _load_from_snapshot(self, date_str: str, _ss) -> None:
        """
        백테스트 모드: 날짜별 스냅샷에서 감성 데이터 로드.

        로드 우선순위:
          1. kr_sentiment_{date}.json 캐시 파일 즉시 로드
          2. 파일 없음 → MacroLoader On-demand 호출로 생성 후 재로드
          3. MacroLoader 실패 → 최종 중립값 폴백 (경고 로그)
        """
        import datetime as _dt
        kr = _ss.load_kr_sentiment(date_str)

        if kr is None:
            # On-demand fetch: 스냅샷이 없으면 MacroLoader로 즉시 생성
            logger.warning(
                f"[BacktestSentiment] {date_str} 스냅샷 없음 — "
                f"MacroLoader on-demand 호출 시작"
            )
            try:
                from src.data.macro_loader import MacroLoader as _ML
                _target = _dt.date.fromisoformat(date_str)
                from src.config.settings import HISTORY_DAYS as _HD
                _fetch_start = (_target - _dt.timedelta(days=max(_HD, 14))).isoformat()
                _ml = _ML()
                _ml.load(_fetch_start, date_str)
                _ml.save_backtest_snapshots([_target])
                kr = _ss.load_kr_sentiment(date_str)
                if kr is not None:
                    logger.info(
                        f"[BacktestSentiment] {date_str} on-demand 생성 완료 "
                        f"(global_index={kr.get('global_index', 1.0):.3f})"
                    )
                else:
                    logger.warning(
                        f"[BacktestSentiment] {date_str} MacroLoader 실행 후에도 "
                        f"스냅샷 없음 — 최종 중립값 사용"
                    )
            except Exception as _me:
                logger.warning(
                    f"[BacktestSentiment] {date_str} MacroLoader on-demand 실패: "
                    f"{_me} — 최종 중립값 사용"
                )
                kr = None

        if kr is not None:
            self.global_index           = kr.get("global_index", 1.0)
            self.kr_sector_scores       = kr.get("kr_sector_scores", {})
            self.kr_sector_multipliers  = kr.get("kr_sector_multipliers", {})
            self._community_sentiment   = kr.get("community_sentiment", 0.5)
            source = kr.get("_source", "snapshot")
            logger.info(
                f"[BacktestSentiment] {date_str} 스냅샷 로드 — "
                f"GlobalIndex={self.global_index:.3f}, "
                f"Sectors={len(self.kr_sector_scores)}, "
                f"Community={self._community_sentiment:.3f} (source={source})"
            )
        else:
            # 최종 폴백: 중립값 (MacroLoader도 실패한 경우에만 도달)
            neutral = _ss.neutral_kr_sentiment()
            self.global_index           = neutral["global_index"]
            self.kr_sector_scores       = neutral["kr_sector_scores"]
            self.kr_sector_multipliers  = neutral["kr_sector_multipliers"]
            self._community_sentiment   = neutral["community_sentiment"]
            logger.warning(
                f"[BacktestSentiment] {date_str} 최종 중립값 사용 "
                f"(MacroLoader 실패 또는 해당일 데이터 없음)"
            )

        # US 스냅샷도 로드해 raw_data 채우기 (us_sector_engine 재계산 방지)
        us = _ss.load_us_sentiment(date_str)
        if us is not None:
            etf_changes = us.get("etf_changes", {})
            self._raw_data = {
                "indices": {
                    "NQ_FUTURES": {"change_pct": us.get("nasdaq_futures_pct", 0.0)},
                    "SPY_FUTURES": {"change_pct": us.get("sp500_futures_pct", 0.0)},
                    "VIX": {"change_pct": us.get("vix_change_pct", 0.0)},
                },
                "sectors": {
                    etf: {"change_pct": pct * 100}
                    for etf, pct in etf_changes.items()
                },
                "headlines": [],
                "drill_down_result": None,
            }
        else:
            self._raw_data = {"indices": {}, "sectors": {}, "headlines": [], "drill_down_result": None}

        self._recent_headlines = []
        self._fetch_timestamp = datetime.datetime.now()

    # ── Context builder ────────────────────────────────────────────────────────

    def build_global_context(self):
        """
        Build and return a fresh GlobalMarketContext every call (Steps 2-6).
        Must be called AFTER fetch_and_calculate_prep_session().

        Cache-free by design: each session (MORNING/AFTERNOON) must produce a
        context built from the live crawler output of that session so that
        drill_down_result is always current.  The snapshot date cache has been
        removed.  The recursion guard is retained as a safety net.

        Returns:
            GlobalMarketContext — fully populated, JSON files saved to DATA_DIR.
            Returns None ONLY on recursive call (programming error).
        """
        # ── Recursion guard (safety net only — not a cache) ───────────────────
        if self._build_in_progress:
            logger.critical(
                "[SentimentPipeline] build_global_context() called RECURSIVELY while "
                "a build is already in progress.  Returning last context.  "
                "Check for unexpected imports or calls inside the builder."
            )
            return self._cached_context

        self._total_build_count += 1
        logger.info(
            f"[GlobalContext] Building fresh context "
            f"(build #{self._total_build_count} — live data, no cache)..."
        )

        self._build_in_progress = True
        try:
            from src.core.global_context import GlobalContextBuilder
            ctx = GlobalContextBuilder().build(
                raw_data=self._raw_data,
                global_index=self.global_index,
                kr_sector_multipliers=self.kr_sector_multipliers,
                # Do NOT pass us_sector_scores — builder must compute fresh so
                # that drill_down_result is applied to the live sector scores.
                recent_headlines=self._recent_headlines if self._recent_headlines else None,
                community_sentiment=self._community_sentiment,
            )
            self._cached_context = ctx  # kept only for the recursion guard fallback
            logger.info(
                f"[GlobalContext] Context ready snapshot={ctx.snapshot_timestamp}"
            )
            return ctx
        finally:
            # Always clear the in-progress flag, even if the build threw
            self._build_in_progress = False

    # ── Accessors used by strategy fallback (when no ctx injected) ────────────

    def get_global_index(self) -> float:
        """Global sentiment index (0.8-1.2)."""
        return self.global_index

    def get_korea_multiplier(self, ticker: str, sector: str) -> float:
        """Per-sector KR score-adjustment multiplier. Defaults to 1.0."""
        return float(self.kr_sector_multipliers.get(sector, 1.0))

    def get_korea_sector_scores(self) -> Dict[str, float]:
        """Cached KR sector sentiment scores (0-1)."""
        return dict(self.kr_sector_scores)

    def get_top_korea_sectors(self, n: int = 3) -> List[str]:
        """Top-n Korean sectors by sentiment score."""
        sorted_sectors = sorted(
            self.kr_sector_scores.items(), key=lambda x: x[1], reverse=True
        )
        return [s for s, _ in sorted_sectors[:n]]


# Global singleton — imported by strategies (fallback) and DataLoader
sentiment_pipeline = SentimentPipelineEngine()
