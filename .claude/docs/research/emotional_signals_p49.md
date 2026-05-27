# EmotionalAI P49 Signal Research — 13 Sentiment/Flow Signals
**Generated:** 2026-05-20
**Purpose:** Research 13 new sentiment/flow signals for EmotionalAI expansion
**Context:** EmotionalAI current baseline: 86K KRW / 9 months, RR 1.61, BEAR RR 2.01. Target: 500K KRW, RR 1:2

---

## Gemini Status
Gemini CLI returned: "You have exhausted your capacity on this model" — rate limit hit.
Research performed via direct WebSearch + codebase analysis fallback.

---

## Signal Matrix

### Signal 1: 재료매매 (Catalyst Trading)
- **Category:** Sentiment/Event-driven
- **Evidence:** DART disclosures trigger immediate price moves; local Korean traders act within minutes of disclosure (15-60 min translation lag for non-Korean readers = alpha window). KOSDAQ especially volatile on major contract/M&A disclosures.
- **Data Source:** DART OpenAPI (FREE, `https://opendart.fss.or.kr/`) — real-time filings; `dart-fss` Python library
- **Signal Definition:** DART filing within 4h of market open (09:00~13:00) in category ["주요계약체결","유상증자","합병","기업인수"] → if filing exists for ticker → catalyst_score = +15 to +25
- **Quantifiable Threshold:** Filing count today > 0 AND filing_type in high-impact list
- **Backtest Availability:** DART API provides historical filings back to 2010. 2023-2024 fully available.
- **EmotionalAI Fit:** HIGH — "재료매매" is core to emotional/impulsive trading persona. Already has hype_bonus structure; can add catalyst_bonus component.
- **Scores:** Data=5, Quantify=4, Alpha=4, Simplicity=3 → **Total: 16/20**

---

### Signal 2: 뉴스매매 (News Intensity Trading)
- **Category:** Sentiment
- **Evidence:** Research shows Korean language KOSPI news volume spikes precede 1-3 day momentum. Information release → interpretation window → price discovery lag.
- **Data Source:** Naver News RSS (FREE, no auth) / BigKinds API (Korea Press Foundation, free tier available) / DART RSS feed
- **Signal Definition:** news_count_today > 3× 20-day average for ticker → news_surge = True → bonus +10 to +15
- **Quantifiable Threshold:** news_count / rolling_mean_20d > 3.0
- **Backtest Availability:** BigKinds has archive back to 1990s. Naver News scraping accessible for 2023-2024.
- **EmotionalAI Fit:** HIGH — already uses news_hype (0~1) in base formula. News intensity as separate count signal is additive.
- **Scores:** Data=4, Quantify=4, Alpha=3, Simplicity=4 → **Total: 15/20**

---

### Signal 3: FOMO (Fear of Missing Out)
- **Category:** Crowd Psychology
- **Evidence:** Documented in Korean retail market 2023-2024 — retail accounts doubled, minor accounts +10x. FOMO episodes cluster during sharp 5-day momentum + new account surge. kospifearandgreed.com tracks KOSPI-specific FOMO index (0-100 scale).
- **Data Source:** KOSPI Fear & Greed Index — `https://kospi.feargreedchart.com/` (FREE JSON API, no key required). Historical data available.
- **Signal Definition:** fear_greed_score > 75 (Greed zone) AND ticker 5-day return > +8% → FOMO_signal = True → apply contrarian penalty -10 (or bypass for momentum entry with high vol)
- **Quantifiable Threshold:** FG_score ∈ [75, 100] = FOMO zone; [0, 25] = Panic zone
- **Backtest Availability:** feargreedchart.com API provides historical JSON. 2023-2024 available.
- **EmotionalAI Fit:** HIGH — directly maps to _FOMO_STRONG/_FOMO_EXTREME constants already in emotional.py (lines 63-65). External FG index can validate internal hype_input.
- **Scores:** Data=5, Quantify=5, Alpha=4, Simplicity=4 → **Total: 18/20**

---

### Signal 4: 패닉셀 (Panic Sell)
- **Category:** Crowd Psychology / Contrarian
- **Evidence:** Korean market shows herding during downturns (academic: "long-term herding primarily emerges during market downturns"). Panic sell episodes: KOSPI drops >2% intraday + foreign net sell surge + VIX spike → reversal within 1-3 days historically.
- **Data Source:** KOSPI Fear & Greed (same as FOMO, score < 25); pykrx OHLCV + foreign net flow; VIX via yfinance (^VIX)
- **Signal Definition:** FG_score < 25 AND KOSPI_1d_return < -2% AND vix_delta > +3 → panic_depth = (25 - FG_score)/25 → INVERSE_ETF_ONLY mode (already implemented in emotional.py)
- **Quantifiable Threshold:** FG < 25 AND daily_drop > -2%
- **Backtest Availability:** Full 2023-2024 — VIX from yfinance, KOSPI from pykrx
- **EmotionalAI Fit:** VERY HIGH — directly augments existing `_PANIC_EXTREME / _PANIC_SOFT` constants. FG external score can replace/validate internal hype_input thresholds (currently 0.35/0.40).
- **Scores:** Data=5, Quantify=5, Alpha=4, Simplicity=5 → **Total: 19/20** ← TOP CANDIDATE

---

### Signal 5: SNS분석 (Social Media Sentiment)
- **Category:** Alternative Data
- **Evidence:** Limited Korean-specific academic evidence. Korean communities (디시인사이드 증권갤러리, 종목토론방) have documented pump-and-dump patterns. Twitter Korean stock sentiment NLP requires custom model.
- **Data Source:** No free official API. Options: 종목토론방 Naver scraping (grey area), 디시인사이드 scraping (unreliable structure). Korean NLP models (KoBERT, KLUE-BERT) require significant setup.
- **Signal Definition:** Community post count spike > 5× baseline + positive sentiment ratio > 70% → social_hype flag
- **Quantifiable Threshold:** Hard to define without real-time API
- **Backtest Availability:** POOR — no structured historical archive available for free
- **EmotionalAI Fit:** MEDIUM — conceptually strong but implementation barrier is very high
- **Scores:** Data=1, Quantify=2, Alpha=3, Simplicity=1 → **Total: 7/20** ← DEPRIORITIZE

---

### Signal 6: 군중심리 (Crowd Psychology — PSY/Contrarian Indicators)
- **Category:** Technical Sentiment
- **Evidence:** PSY (Psychological Line) = % of up-days in N days. Classic Korean contrarian indicator used by retail. High PSY (>75%) = overbought crowd, Low PSY (<25%) = oversold crowd.
- **Data Source:** pykrx OHLCV — computed locally from historical closes. 100% free.
- **Signal Definition:** PSY_12 = count(up_days, 12d) / 12 × 100; PSY > 75 → crowd_overextended (contrarian short signal); PSY < 25 → crowd_oversold (contrarian long signal)
- **Quantifiable Threshold:** PSY > 75 (overbought) / PSY < 25 (oversold) — classic thresholds
- **Backtest Availability:** EXCELLENT — computed from pykrx OHLCV, full 2023-2024
- **EmotionalAI Fit:** HIGH — simple, computable, aligns with divergence/contrarian theme. Can integrate as psy_crowd_factor into divergence_bonus calculation.
- **Scores:** Data=5, Quantify=5, Alpha=3, Simplicity=5 → **Total: 18/20**

---

### Signal 7: 네이버 트렌드 급상승 (Naver Search Trend Spike)
- **Category:** Alternative Data / Retail Attention
- **Evidence:** Search volume spikes precede retail attention influx (investor attention hypothesis, Da et al. 2011 — applicable to Korean market via Naver as dominant search engine). Naver holds ~60% Korean search market.
- **Data Source:** Naver DataLab API (FREE, requires Naver developer account — free registration). `datalab.naver.com/search.naver` — provides relative search volume by keyword + date. Historical data available.
- **Signal Definition:** naver_trend_ratio = today_search_volume / 30d_avg_volume; if ratio > 2.5 → attention_spike = True → attention_bonus +8
- **Quantifiable Threshold:** ratio > 2.5 (150% above 30d average)
- **Backtest Availability:** GOOD — Naver DataLab provides historical data for 2023-2024 (requires keyword = company name or ticker)
- **EmotionalAI Fit:** MEDIUM-HIGH — complementary to news_hype. Measures retail retail discovery, not just news.
- **Scores:** Data=4, Quantify=4, Alpha=3, Simplicity=3 → **Total: 14/20**

---

### Signal 8: 장바구니지표 (Naver Cart/Watchlist Indicator)
- **Category:** Alternative Data
- **Evidence:** No published academic evidence found. Naver Finance's 관심종목 (watchlist) feature tracks retail interest. However, Naver does NOT expose this data via public API.
- **Data Source:** No official API. Would require scraping Naver Finance's popular stocks or "관심종목 급상승" section — unstable, no historical archive.
- **Signal Definition:** Cannot define precisely without data access
- **Backtest Availability:** POOR — no structured historical data available
- **EmotionalAI Fit:** LOW (data barrier too high)
- **Scores:** Data=1, Quantify=1, Alpha=2, Simplicity=1 → **Total: 5/20** ← SKIP

---

### Signal 9: 네이버증권 검색위상권 (Naver Finance Search Ranking)
- **Category:** Alternative Data / Retail Attention
- **Evidence:** Stocks appearing in Naver Finance "인기검색" top 10 show elevated intraday volatility and retail trading activity. Similar to Robinhood "most popular" effect documented in US markets.
- **Data Source:** Naver Finance popular search ranking page — can be scraped (BeautifulSoup). However, no official API, and historical data requires daily snapshots (no archive).
- **Signal Definition:** ticker in top_10_naver_search_today → naver_rank_flag = True → bonus +5
- **Quantifiable Threshold:** Rank ≤ 10 (binary)
- **Backtest Availability:** POOR — no historical archive. Real-time only going forward.
- **EmotionalAI Fit:** MEDIUM — easy real-time implementation but no backtest possible for standard 9-month validation set
- **Scores:** Data=2, Quantify=3, Alpha=3, Simplicity=4 → **Total: 12/20**

---

### Signal 10: 외국인/기관 수급 (Foreign/Institutional Net Flow)
- **Category:** Flow / Institutional
- **Evidence:** STRONG — Foreign flows in Korean market show strong predictive power, especially during crisis periods. Research confirms foreign investors have "durable private information rather than temporary price impact" (t=16.35 for trading value normalized flow). KRX mandates disclosure of investor-type disaggregated data.
- **Data Source:** pykrx `get_market_trading_value_by_ticker()` — FREE, returns foreign/institution/individual net buys daily. Already used in system (D-1 fix in P26).
- **Signal Definition:** foreign_net_3d = sum(foreign_net_buy, 3 days) / market_cap; if foreign_net_3d > +0.5% → foreign_accumulation = True → flow_bonus +10; if < -0.5% → distribution = True → penalty -8
- **Quantifiable Threshold:** 3-day cumulative net / market_cap ∈ [-0.5%, +0.5%] as neutral zone
- **Backtest Availability:** EXCELLENT — pykrx full history 2023-2024
- **EmotionalAI Fit:** VERY HIGH — already partially implemented (investor_flow field). Expanding to 3-day cumulative trend is incremental.
- **Scores:** Data=5, Quantify=5, Alpha=5, Simplicity=4 → **Total: 19/20** ← TOP CANDIDATE

---

### Signal 11: 거래대금 (Trading Value Surge)
- **Category:** Flow / Volume Quality
- **Evidence:** Intraday momentum study on KOSPI 200 using 30-minute data confirms volume/trading value as key momentum predictor. Trading value (price × volume) better than raw volume as it accounts for price level. HunterAI already uses vol_ratio ≥ 3× — EmotionalAI can use trading_value_ratio.
- **Data Source:** pykrx `get_market_ohlcv_by_ticker()` — returns trading value (거래대금) column directly. FREE.
- **Signal Definition:** tv_ratio = today_trading_value / 20d_avg_trading_value; if tv_ratio > 2.0 → value_surge = True → vol_multiplier boost; if tv_ratio > 3.0 → strong_value_surge = True
- **Quantifiable Threshold:** tv_ratio > 2.0 (moderate surge) / > 3.0 (strong surge)
- **Backtest Availability:** EXCELLENT — pykrx full history
- **EmotionalAI Fit:** HIGH — complements existing vol_multiplier (_calculate_volume_multiplier). Trading value ratio can replace/augment raw volume ratio.
- **Scores:** Data=5, Quantify=5, Alpha=4, Simplicity=5 → **Total: 19/20** ← TOP CANDIDATE

---

### Signal 12: K커플링매매 (K-Coupling — US→KR Correlation)
- **Category:** Macro / Cross-Market
- **Evidence:** Empirical study (IDEAS/REPEC): "Do S&P 500 and KOSPI Move Together?" — YES with functional regression showing ~0.6-0.8 correlation, stronger during high-vol periods. Opening price of Korean market reflects overnight US moves. US futures (S&P/NASDAQ) → KOSPI gap prediction.
- **Data Source:** yfinance — ^GSPC (S&P500), ^NDX (NASDAQ), ^VIX overnight returns. FREE. Already available via existing GlobalMarketContext.
- **Signal Definition:** us_overnight_return = (S&P500_close - S&P500_prev_close)/S&P500_prev_close; if > +1% → korea_gap_up_prob high → coupling_signal = +1; if < -1% → coupling_signal = -1. Sector mapping: SOXX→반도체, XLK→IT.
- **Quantifiable Threshold:** us_overnight_return threshold ±1% (moderate) / ±2% (strong)
- **Backtest Availability:** EXCELLENT — yfinance full history, already in system via us_kr_bridge.py
- **EmotionalAI Fit:** VERY HIGH — already exists as us_sentiment in base formula (weight 0.50). Coupling can be a sector-level refinement layer.
- **Scores:** Data=5, Quantify=5, Alpha=4, Simplicity=5 → **Total: 19/20**

---

### Signal 13: 미국채 금리 (US 10Y Treasury Yield)
- **Category:** Macro / Risk-off
- **Evidence:** US-Korea bond yield linkage is empirically strong (ScienceDirect study: "US level factor makes largest contribution to Korea term structure"). High US yields → risk-off → KOSPI growth/tech pressure. FRED provides free data.
- **Data Source:** yfinance `^TNX` (US 10Y yield) or FRED API (free). Historical 2023-2024 available.
- **Signal Definition:** us10y_delta = today_yield - prev_yield; if us10y_delta > +0.10 (10bp spike) → risk_off_signal = True → confidence_multiplier × 0.85; if us10y_delta < -0.10 → risk_on_signal = True → multiplier × 1.10
- **Quantifiable Threshold:** daily yield change ±10bp (0.10%)
- **Backtest Availability:** EXCELLENT — yfinance / FRED, full history
- **EmotionalAI Fit:** HIGH — already classified via VIX+USDKRW in classify_env_regime(). US 10Y yield change is additive macro signal that specifically targets TECH/GROWTH stocks in KOSPI.
- **Scores:** Data=5, Quantify=5, Alpha=3, Simplicity=5 → **Total: 18/20**

---

## Priority Ranking Table

| Rank | # | Signal | Score | Data | Quantify | Alpha | Simple | Backtest |
|------|---|--------|-------|------|----------|-------|--------|----------|
| 1 | 4 | 패닉셀 (Panic Sell / FG Index) | **19** | 5 | 5 | 4 | 5 | EXCELLENT |
| 1 | 10 | 외국인기관 수급 (Foreign Flow) | **19** | 5 | 5 | 5 | 4 | EXCELLENT |
| 1 | 11 | 거래대금 (Trading Value) | **19** | 5 | 5 | 4 | 5 | EXCELLENT |
| 1 | 12 | K커플링 (US→KR Coupling) | **19** | 5 | 5 | 4 | 5 | EXCELLENT |
| 5 | 3 | FOMO (FG Index >75) | **18** | 5 | 5 | 4 | 4 | EXCELLENT |
| 5 | 6 | 군중심리 PSY | **18** | 5 | 5 | 3 | 5 | EXCELLENT |
| 5 | 13 | 미국채 금리 | **18** | 5 | 5 | 3 | 5 | EXCELLENT |
| 8 | 1 | 재료매매 (DART Catalyst) | **16** | 5 | 4 | 4 | 3 | EXCELLENT |
| 9 | 2 | 뉴스매매 (News Count) | **15** | 4 | 4 | 3 | 4 | GOOD |
| 10 | 7 | 네이버 트렌드 | **14** | 4 | 4 | 3 | 3 | GOOD |
| 11 | 9 | 네이버 검색위상권 | **12** | 2 | 3 | 3 | 4 | POOR |
| 12 | 5 | SNS분석 | **7** | 1 | 2 | 3 | 1 | POOR |
| 13 | 8 | 장바구니지표 | **5** | 1 | 1 | 2 | 1 | POOR |

---

## Top 3 Implementation Candidates for P49

### Candidate A: 패닉셀/FOMO — KOSPI Fear & Greed External Index (Score: 19+18)
**Why:** Signals 3+4 are from the SAME data source (feargreedchart.com free API). One fetch yields both FOMO detection (FG>75) and Panic detection (FG<25). Directly maps to existing _PANIC_EXTREME/_FOMO_STRONG constants in emotional.py. Replaces/validates internal hype_input thresholds with external crowd consensus.

**Implementation:**
```python
# feargreedchart.com free API
import requests
resp = requests.get("https://kospi.feargreedchart.com/api/latest")
fg_score = resp.json()["value"]  # 0-100
```

### Candidate B: 거래대금 비율 — Trading Value Ratio (Score: 19)
**Why:** pykrx already in the system. Trading value (거래대금) is stronger than volume ratio because it's price-adjusted. Complements existing vol_multiplier in emotional.py line 30. Lowest implementation risk.

**Implementation:**
```python
# pykrx — already imported in system
from pykrx import stock
df = stock.get_market_ohlcv_by_date(start, end, ticker)
tv_ratio = df["거래대금"].iloc[-1] / df["거래대금"].rolling(20).mean().iloc[-1]
```

### Candidate C: 외국인/기관 수급 3일 누적 (Score: 19)
**Why:** Already partially implemented (D-1 fix in P26). Extending from single-day to 3-day cumulative trend captures institutional conviction. Highest alpha evidence in academic literature (t=16.35).

**Implementation:**
```python
# pykrx — already in system
from pykrx import stock
flow_df = stock.get_market_trading_value_by_ticker(date, market="KOSPI")
# foreign_net_3d = cumulative sum over D-1, D-2, D-3
```

---

## Real-time vs Backtest Applicability

| Signal | Real-time (Live) | Backtest (2023-2024) | Notes |
|--------|-----------------|---------------------|-------|
| Panic/FOMO FG Index | YES (API) | YES (historical JSON) | Best of both |
| Foreign Flow | YES (pykrx D-1) | YES (full history) | D-1 lag required |
| Trading Value | YES (pykrx D-1) | YES (full history) | D-1 lag required |
| K-Coupling | YES (yfinance) | YES (full history) | 0-lag (overnight) |
| US 10Y Yield | YES (yfinance) | YES (full history) | 0-lag (overnight) |
| PSY Crowd | YES (computed) | YES (computed) | 0-lag from OHLCV |
| DART Catalyst | YES (API) | YES (archive) | Needs 09:00 check |
| News Count | YES (scraping) | PARTIAL (BigKinds) | Complex setup |
| Naver Trend | YES (DataLab) | PARTIAL (manual) | Account required |
| Naver Ranking | YES (scraping) | NO archive | Real-time only |
| SNS Analysis | PARTIAL (scraping) | NO | High complexity |
| Naver Cart | NO | NO | No data available |

---

## P49 Recommended First Implementation: Signals 3+4 (FOMO/Panic FG Index)

**Rationale:**
1. ONE data fetch → TWO signals (FOMO + Panic Sell)
2. FREE API, no authentication, historical data available
3. Directly integrates with existing classify_env_regime() and _PANIC_EXTREME constants
4. Highest combined score (18+19=37) with lowest integration complexity
5. 2023-2024 backtest validation possible via historical JSON endpoint

**Second Priority:** Signal 11 (거래대금 tv_ratio) — zero new dependencies, pykrx already imported

**Third Priority:** Signal 10 (Foreign Flow 3-day cumulative) — highest alpha evidence, incremental change from existing D-1 single-day

---

## Data Sources Summary

| Source | Cost | Auth | Historical | Library |
|--------|------|------|-----------|---------|
| feargreedchart.com API | FREE | None | YES | requests |
| pykrx | FREE | None | YES (2000+) | pykrx |
| yfinance | FREE | None | YES (1980+) | yfinance |
| DART OpenAPI | FREE | API Key (free reg) | YES (2010+) | dart-fss |
| Naver DataLab API | FREE | Naver Dev Account | YES | requests |
| BigKinds (news) | FREE tier | Registration | YES (1990+) | requests |
| FRED API | FREE | API Key (free) | YES | fredapi |
| Naver Finance scraping | FREE | None | NO archive | BeautifulSoup |
| SNS/Twitter | PAID | YES | NO | N/A |

---
*Research date: 2026-05-20 | Method: WebSearch + codebase analysis (Gemini CLI unavailable - capacity exhausted)*
