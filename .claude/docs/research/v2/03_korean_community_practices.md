# Korean Investor Communities & Real Practice

## Source: WebSearch research compilation (May 2026)

---

## 1. Most Popular Swing Trading Setups Among Korean Retail Traders

### Primary Technical Approaches
Korean retail traders ("개미투자자") predominantly use:
- **이동평균선 기반 매매**: MA5, MA20, MA60 as entry/exit triggers
- **골든크로스/데드크로스**: MA20 crossing MA60 — most watched signal
- **볼린저밴드 터치 매매**: Buy at lower band, sell at upper band
- **MACD 히스토그램 전환**: Histogram turning positive as entry signal
- **RSI 과매도 반등**: RSI < 30 then bouncing as buy trigger

### Korean HTS (Home Trading System) Default Setup
From 토스증권, 키움 영웅문, 미래에셋 community recommendations:
```
상단 지표 (Trend):
1. 이동평균선 (5, 20, 50, 150, 200일)
2. 볼린저 밴드 (변동성 구간)
3. 매물대 분석 (거래량 집중 구간)

하단 지표 (Timing):
1. MACD (골든/데드크로스)
2. RSI (과매수/과매도)
3. 모멘텀 (추세 전환)
```

### Community "필승패턴" (Must-Win Patterns)
1. **눌림목 후 재상승**: Stock breaks out → pulls back to 20MA → buys on first bounce
2. **거래량 동반 돌파**: Price breaks resistance with volume ≥ 2× average
3. **수급 삼박자 + 기술적 돌파**: Foreign + institutional buying + technical breakout simultaneous
4. **RSI 30 반등**: RSI touches 30 in uptrend context → buy with stop below recent low

---

## 2. Korean Investment YouTube & Influencer Methodologies

### Common Teaching Approaches
Based on community discussions, popular Korean stock YouTube channels teach:
- **테마 사이클 포착**: Identify which theme (반도체, 2차전지, 바이오) is rotating
- **수급 우선 원칙**: "수급이 기술적 분석보다 우선" — flow analysis trumps TA
- **2단계 진입법**: Wait for breakout confirmation (stage 1), enter on pullback (stage 2)
- **손절 우선주의**: Cut losses at 3-5% rather than holding hoping for recovery

### Market Theme Timing
Korean retail community consensus on theme trading:
- Themes exhaust in 3–5 trading sessions typically
- Entering on session 4+ of a theme move is statistically poor
- First-mover advantage critical — "1등주 따라가기" (follow the sector leader)

---

## 3. 수급 (Institutional/Foreign Flow) Analysis Practices

### Real-World Usage of Investor Flow Data
Korean traders consult 수급 data available through:
- **KRX Data Marketplace**: Daily institutional/foreign net buy by stock
- **증권사 MTS**: Real-time estimated 수급 (e.g., KB증권, Samsung Securities)
- **네이버 금융**: End-of-day investor breakdown (개인/기관/외국인)
- **KIS API**: `v1/quotations/foreign-institution-total` endpoint for institutional+foreign aggregate

### Key 수급 Thresholds Used by Korean Traders
| Signal | Threshold | Interpretation |
|--------|-----------|---------------|
| Foreign net buy | 외국인 순매수 > 50억 KRW/day | Meaningful foreign interest |
| Institutional net buy | 기관 순매수 > 30억 KRW/day | Institutional accumulation |
| 연기금 (pension) buying | Any positive | Strong bull signal (smart money) |
| 개인 net sell (retail selling) | 개인 순매도 while 외인+기관 buy | Optimal entry setup |
| 프로그램 매수 (program buy) | 비차익 > 차익 | Real institutional demand |

### 수급 삼박자 (Triple Flow Alignment)
The most powerful signal Korean traders watch:
- **외국인 순매수** (foreign net buying)
- **기관 순매수** (institutional net buying)  
- **개인 순매도** (retail net selling — contrarian signal)

When all three align: Strong upward price prediction over 5-20 day horizon.

Academic evidence: Foreign net purchases showed "persistent positive impact on stock returns throughout the 20-year sample period" (2005-2024 VAR model study, Korean DBpia research).

### 기관 투자자 Type Ranking (by Signal Strength)
1. **연기금 (National Pension Service)**: Strongest signal — long-term accumulation
2. **투신 (investment trusts)**: Medium signal
3. **은행/보험**: Weaker signal (often hedging)
4. **금융투자 (prop desk)**: Can be technical/algorithmic — mixed signal

---

## 4. Korean HTS Algorithmic Features for Swing Trading

### 키움 영웅문 (Kiwoom HTS)
- **조건검색기**: Condition screener with 50+ technical criteria
- Built-in conditions: "20일선 골든크로스", "거래량 급등", "신고가 갱신"
- OpenAPI access: Historical OHLCV + daily 수급 data via `get_market_trading_value_by_investor()`
- Data depth: 10+ years historical daily data available
- Rate limits: Queries limited per second (must throttle)

### KIS (Korea Investment Securities) OpenAPI
- REST API for real-time quotes and historical data
- Endpoint: `v1/quotations/foreign-institution-total` for institutional flow
- Available data: T-1 (previous day) 수급 data accessible same evening
- Python SDK: Official samples on GitHub (koreainvestment/open-trading-api)

### pykrx Library Capabilities
```python
# Key functions for swing trading:
get_market_ohlcv_by_date()         # Historical OHLCV
get_market_trading_value_by_investor()  # Institutional/foreign/retail net buy
get_market_fundamental_by_date()   # PER, PBR, EPS, BPS
get_shorting_investor_value_by_date()   # Short selling by investor type
get_market_cap_by_date()           # Market cap data
```
- Weakness: Scrapes KRX/Naver Finance website → may break if HTML changes
- Coverage: KOSPI, KOSDAQ, ETF, derivatives

---

## 5. 테마주 (Theme Stocks) in Korean Market

### Theme Cycle Dynamics
Korean market characterized by rapid theme rotation:
- **Duration**: Typical theme lasts 3–15 trading sessions
- **Rotation speed**: Faster than US market due to higher retail participation (60-65% of turnover)
- **Popular themes 2024-2025**: 반도체(AI), 2차전지(EV), 방산(defense), 원전(nuclear), K-뷰티, 바이오

### Algorithmic Handling of Themes
For swing trading systems:
- Avoid chasing themes after 3+ sessions of outperformance
- Theme momentum is valid for entry on session 1-2 only
- Theme exhaustion signal: Volume declining while price rises + RSI > 75
- Tag trades with theme label for attribution analysis

---

## 6. Community Consensus: Best Swing Books (Korean Market)

### Referenced Materials
Korean trading community frequently cites:
- **"주식투자 절대지식"** series (Korean-language technical analysis)
- **Translated works**: "Trading in the Zone" (Mark Douglas), "How to Make Money in Stocks" (O'Neil) adapted for Korean market
- William O'Neil's CAN SLIM system adapted: Koreans use it with 수급 overlay
- **"거인의 포트폴리오"**: Korean book on factor investing

### Key Community Wisdom
- 수급 analysis is uniquely important in Korean market vs global books
- "외국인이 사면 따라 사라" (buy what foreigners buy) — popular but oversimplified
- More nuanced: "연기금+외국인 동시 매수 + 기술적 돌파 = 최강 신호"

---

## 7. Korean Proprietary Trading Practices

### Known Information (Limited)
- Korean prop desks (증권사 자기매매) are active in program trading
- 차익거래 (arbitrage) between KOSPI 200 futures and basket
- 비차익 프로그램 (non-arbitrage program) = real directional institutional buying
- When 비차익 프로그램 순매수 > 차익 프로그램 = genuine institutional demand signal

---

## 8. Common Mistakes Korean Swing Traders Make

### Community-Identified Errors
1. **테마 추격 매수**: Buying theme stocks after 3+ day run (chasing)
2. **손절 회피**: Refusing to cut losses at -5% → holding to -20%+
3. **물타기 (averaging down)**: Adding to losing positions → compounds losses
4. **단순 수급 추종**: Following foreign buy without checking technical context
5. **변동성 무시**: Buying volatile KOSDAQ stocks without ATR-based sizing
6. **거래세 무시**: Forgetting 0.18% sell tax + 0.004% KRX fee reduces edge

### Practical Risk Metrics
- Round-trip friction: ~0.19% before broker commission
- Break-even trade edge required: > 0.30% per trade for profitability
- Average retail trader holding period: Too short for swing (3-5 days, often exits on first down day)

---

## 9. Seasonal Patterns Discussed in Korean Community

### 1월 효과 (January Effect)
- Year-end tax loss selling → rebound in January
- Evidence in Korean market is mixed (less pronounced than US)
- Small-cap KOSDAQ stocks show stronger January effect than KOSPI large-caps

### 배당시즌 (Dividend Season)
- Korean companies primarily pay year-end dividends (December record date)
- Pre-dividend buy: Accumulate high-yield stocks Oct-Nov
- Post-dividend drop: Ex-dividend date often creates selling pressure in January
- Swing opportunity: Buy dividend stocks on post-ex-date dip (usually recovers within 2-4 weeks)

### MSCI Rebalancing Effects
- MSCI Korea semi-annual rebalancing (May and November)
- Stocks added → buying pressure 1-2 weeks before effective date
- Stocks removed → selling pressure
- Impact window: 5-10 trading days before rebalancing
- Strategy: Buy predicted additions 2-3 weeks early; sell on inclusion

---

## 10. 단타 vs 스윙 Community Consensus

### Holding Period Debate
| Style | Holding Period | Community View |
|-------|---------------|----------------|
| 단타 (day trade) | Same day | High stress, high fee; 0.19% round-trip friction kills small edges |
| 단기 스윙 | 2-5 days | Favored by active traders; sweet spot for momentum |
| 스윙 | 5-10 days | Best risk-adjusted returns per community consensus |
| 포지션 | 10-30 days | Best for trend followers; needs strong conviction |

### Community Optimal: 5-7 Day Swing
- Long enough to capture meaningful price moves (5-10%)
- Short enough to avoid earnings risk (Korean companies report quarterly)
- Aligns with 수급 data refresh cycle (weekly institutional positioning)
- Most community members agree: 5일 스윙이 개인투자자에게 최적

---

## Sources Referenced
- [KRX Data Marketplace — Investor Trading](https://data.krx.co.kr/contents/MDC/MDI/outerLoader/index.cmd?screenId=MDCSTAT024)
- [pykrx — GitHub](https://github.com/sharebook-kr/pykrx)
- [KIS OpenAPI — GitHub](https://github.com/koreainvestment/open-trading-api)
- [Korean Stock Trading Journal — JournalPlus](https://journalplus.co/markets/korean-stock-market-journal/)
- [Korean Retail Investor Behavior — Acadian](https://www.acadian-asset.com/investment-insights/owenomics/the-squid-game-stock-market)
- [Foreign Net Buy Impact Study — DBpia](https://www.dbpia.co.kr/pdf/pdfView.do?nodeId=NODE12425689)
- [Korean Algo Trading — Namu Wiki](https://namu.wiki/w/%EC%95%8C%EA%B3%A0%EB%A6%AC%EC%A6%98%20%ED%8A%B8%EB%A0%88%EC%9D%B4%EB%94%A9)
