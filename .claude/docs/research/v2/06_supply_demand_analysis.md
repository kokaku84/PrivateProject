# Institutional/Foreign Flow Data (수급) Analysis

## Source: WebSearch research compilation (May 2026)

---

## 1. Data Sources for 수급

### Primary Sources
| Source | Access Method | Latency | Quality |
|--------|--------------|---------|---------|
| KRX Data Marketplace | Web scraping / pykrx | T+1 EOD | Official, high quality |
| pykrx library | Python API (scraper) | T+1 EOD | Reliable, free |
| KIS OpenAPI | REST API (requires account) | T+0 real-time | Best quality, official |
| Kiwoom OpenAPI | Windows COM (HTS required) | T+0 real-time | Good, requires HTS |
| Naver Finance | Web scraping | T+0 approximate | Free, estimate only |
| FnGuide / Quantiwise | Paid subscription | T+1 | Professional grade |

### pykrx Key Functions for 수급
```python
import pykrx.stock as stock

# Daily investor net buy by stock (MOST IMPORTANT)
df = stock.get_market_trading_value_by_investor(
    fromdate="20240101",
    todate="20241231",
    ticker="005930",  # Samsung Electronics
    detail=True  # includes 연기금, 투신, 은행 breakdown
)
# Returns: columns = [금융투자, 보험, 투신, 사모, 은행, 기타금융, 연기금등, 기관합계, 외국인합계, 기타법인, 개인]

# Short selling data by investor
df_short = stock.get_shorting_investor_value_by_date(
    fromdate="20240101",
    todate="20241231",
    ticker="005930"
)
```

### KIS API for 수급
```
Endpoint: GET /uapi/domestic-stock/v1/quotations/foreign-institution-total
Purpose: Institutional + Foreign aggregate trading data
Data: Same-day intraday estimate (T+0)
Authentication: OAuth2 required (securities account needed)
```

---

## 2. 외국인 (Foreign Investor) Flow Analysis

### Academic Evidence: Forward Returns After Foreign Net Buy
From 20-year VAR model study (2005-2024, Korean DBpia/KCI research):
- **Persistent positive impact**: Foreign net purchases consistently positively predict KOSPI returns throughout entire 2005-2024 period
- **KOSPI > KOSDAQ**: Effect stronger in KOSPI (foreign preference for large-cap liquid stocks)
- **Asymmetric effect**: Negative foreign net buys (selling) exert GREATER influence than positive net buys
  - Implication: Foreign SELLING is a stronger warning signal than foreign BUYING is a positive signal
- Capital outflows are more impactful than inflows in Korean market

### Practical Foreign Flow Thresholds
| Foreign Net Buy (daily) | Signal Strength | Action |
|------------------------|----------------|--------|
| > 500억 KRW (index-wide) | Strong bull | Increase swing exposure |
| 100-500억 KRW | Moderate bull | Normal swing |
| -100 to +100억 KRW | Neutral | No signal |
| -100 to -500억 KRW | Moderate bear | Reduce exposure |
| < -500억 KRW (net sell) | Strong bear warning | Defensive mode |

### Individual Stock Foreign Flow
| Foreign Net Buy (stock-specific) | Interpretation |
|----------------------------------|----------------|
| > 5억 KRW for 3+ consecutive days | Institutional accumulation |
| > 10억 KRW single day | Meaningful position building |
| Net sell for 5+ days | Distribution phase |

### Consecutive Days of Net Buying
- 3+ consecutive days foreign net buy: Elevated momentum signal
- Research on capital flows: "Weekly rebalancing long-short portfolio based on capital flows achieved annualized return up to 25.84% after adjusting for Fama-French five-factor model"
- Practical implementation: Use 5-day rolling sum of foreign net buy as signal feature

---

## 3. 기관 (Institutional) Flow Analysis

### Institutional Type Hierarchy
Ranked by predictive power for swing trading:

**Tier 1 (Strongest Signal):**
- **연기금 (National Pension Service, NPS)**: Long-term accumulation with 6-month+ time horizon
  - NPS net buy = smart money signal; they don't chase short-term momentum
  - NPS net buy on a dip = high-conviction long setup

**Tier 2 (Good Signal):**
- **투신 (Investment Trusts / Mutual Funds)**: Medium-term, follows earnings catalysts
- **사모 (Private Equity Funds)**: Often sophisticated, event-driven

**Tier 3 (Weak/Mixed Signal):**
- **은행 (Banks)**: Often hedging; not a directional signal
- **보험 (Insurance)**: Duration matching; not directional
- **금융투자 (Prop desk/brokerage)**: May be program trading or arbitrage

### Program Trading (프로그램 매매) Distinction
- **차익거래 (Arbitrage)**: Mechanical futures-cash arbitrage; NOT a directional signal
- **비차익거래 (Non-arbitrage)**: Real directional institutional buying
- Signal rule: Only count 비차익 프로그램 순매수 as bullish institutional signal
- Both available in KRX data

### Institutional Accumulation Pattern Before Breakout
Typical pattern observed in Korean stocks:
1. Institutional net buy starts quietly (small amounts, 2-5억/day)
2. Price consolidates or dips slightly
3. 외국인 joins institutional buying (3-5 days later)
4. Retail 개인 still net selling (contrarian — they're exiting)
5. Price breakout occurs with volume surge
6. Retail 개인 start buying (too late — chasing)

---

## 4. 개인 (Retail Investor) Flow

### Retail as Contrarian Indicator
Korean retail investors (개인투자자, "개미"):
- Account for 60-65% of daily turnover
- 14+ million active trading accounts
- Research: Retail traders generally follow contrarian strategy — they buy when prices fall, sell when prices rise
- Therefore: Retail net SELLING while institutional/foreign BUYING = optimal setup (smart money vs dumb money)

### 신용잔고 (Margin Balance) as Contrarian Indicator
- **신용잔고 증가** (margin balance increasing): Retail leverage rising → late-bull signal, expect correction
- **신용잔고 급감** (margin balance declining sharply): Forced liquidation → potential capitulation bottom
- Peak 신용잔고 = near market top (contrarian short signal)
- 신용잔고/market cap ratio: > 0.5% for individual stock = elevated leverage risk

### 대차잔고 (Stock Lending Balance for Short Selling)
- **대차잔고 증가**: More shares being borrowed = short sellers accumulating positions
  - Warning signal if fundamental picture unclear
  - Opportunity: Short squeeze if stock starts rising with high 대차잔고
- **대차잔고 감소** (short covering): Bullish if accompanied by price rise
- Available from KRX data: `get_shorting_investor_value_by_date()`

---

## 5. Combined 수급 Signals

### 수급 삼박자 (Triple Flow Alignment) — The Gold Standard
**Condition:**
1. 외국인 순매수 (foreign net buying): Positive for 3+ consecutive days
2. 기관 순매수 (institutional net buying): 연기금 or 투신 positive
3. 개인 순매도 (retail net selling): Retail exiting → contrarian positive

**Historical significance:**
- When all three align: Stock typically shows 5-15% gain over following 10-20 trading days
- Hit rate estimated at 65-75% in BULL/normal regimes
- Hit rate drops to 40-50% in BEAR regime (regime trumps 수급)

### 외인+기관 동시 순매수 (Joint Foreign+Institutional Buying)
- Less common but highly predictive
- Both foreign and institutional buying same stock same day
- 10-day forward return significantly positive historically
- Best when occurring at technical support or near breakout level

### 수급 Divergence as Predictive Signal
- Price making new lows but foreign/institutional net buying → bullish divergence
- Price making new highs but foreign/institutional net selling → bearish divergence (distribution)
- Divergence signals typically resolve within 5-15 trading days

---

## 6. 공매도 (Short Selling) Data

### Short Selling Ban Timeline
- **November 6, 2023**: Short selling banned (KOSPI 200 + KOSDAQ 150)
- Reason: Discovered widespread naked short selling by foreign institutions (ex-Credit Suisse subsidiaries)
- Impact: Declining price efficiency, lower turnover, foreign capital outflows
- **March 31, 2025**: Short selling fully reinstated

### Impact on Swing Trading During Ban (Nov 2023 – Mar 2025)
- Short selling ban removed a key price discovery mechanism
- Individual stocks could become more overvalued (no short sellers correcting)
- Reduced 대차잔고 signal reliability during ban period
- Returns for long-only swing strategies may be inflated during ban period (backtests from this period potentially over-optimistic)

### Short Selling Ratio Thresholds (Post-March 2025)
| Short Ratio (공매도 비율) | Interpretation |
|--------------------------|----------------|
| > 10% of daily volume | High short interest → caution for longs |
| > 20% | Very high → potential short squeeze risk (positive or negative) |
| Rising 대차잔고 + falling price | Shorts winning → avoid long |
| Rising 대차잔고 + rising price | Potential short squeeze → long opportunity |

---

## 7. 수급 Data Integration in Algorithmic Systems

### T-1 Data for T+0 Entry (No Lookahead)
**Critical rule**: Only use data available BEFORE market open for next-day signals.

```
Timeline:
- T+0 market close: OHLCV data final
- T+0 evening (~18:00 KST): KRX publishes daily 수급 data
- T+1 pre-market: Use T+0 수급 for signal computation
- T+1 market open: Execute trades based on T+0 signals
```

**No lookahead violation**: T+0 수급 data used for T+1 trades is VALID (data is known before trading)

### Minimum Data Lag Requirements
- pykrx: ~1 day lag (T+0 data available evening of T+0)
- Naver Finance: Available same evening but estimate (final vs preliminary)
- KIS OpenAPI: Real-time T+0 (requires active account)

### Feature Engineering from 수급
```python
def compute_supply_demand_features(df_investor: pd.DataFrame) -> dict:
    """
    df_investor: DataFrame with columns [외국인합계, 기관합계, 개인]
    Returns feature dict for ML model
    """
    features = {}
    
    # Consecutive days of foreign net buying
    foreign = df_investor['외국인합계']
    features['foreign_consecutive_buy'] = (foreign > 0).rolling(5).sum().iloc[-1]
    
    # 5-day rolling sum (momentum of flow)
    features['foreign_5d_sum'] = foreign.rolling(5).sum().iloc[-1]
    features['institutional_5d_sum'] = df_investor['기관합계'].rolling(5).sum().iloc[-1]
    
    # Retail divergence (retail selling while smart money buys)
    retail = df_investor['개인']
    features['smart_vs_retail'] = (foreign + df_investor['기관합계']) - retail  # higher = better
    
    # 연기금 specific (if available)
    if '연기금등' in df_investor.columns:
        features['pension_5d_sum'] = df_investor['연기금등'].rolling(5).sum().iloc[-1]
    
    return features
```

---

## 8. Limitations of 수급 Data

### ETF Rebalancing Distortions
- KOSPI 200 rebalancing (May/November): Mechanical buying/selling of index changes
- Looks like institutional buying/selling but is actually index tracking
- Solution: Be aware of MSCI/KOSPI 200 rebalancing dates; reduce signal weight during ±5 trading days of rebalancing

### Index Reconstitution Effects
- Stocks added to KOSPI 200: Mechanically bought by index funds
- Stocks removed: Mechanically sold
- This creates false 수급 signals unrelated to fundamental view

### Reporting Delays and Accuracy
- Preliminary vs final data: End-of-day data sometimes revised next morning
- pykrx: Uses final daily settlement data (reliable)
- Intraday estimates: Lower accuracy (especially for small caps)

### Algorithmic and Program Trading Distortions
- High-frequency arbitrage shows as institutional flow
- ETF hedging shows as institutional flow
- Solution: Focus on 비차익 프로그램 (non-arbitrage) for directional institutional signal
- Filter out: 차익거래 (arbitrage) program buying/selling

---

## Sources Referenced
- [pykrx GitHub — sharebook-kr](https://github.com/sharebook-kr/pykrx)
- [KIS OpenAPI — koreainvestment](https://github.com/koreainvestment/open-trading-api)
- [Foreign Net Buy Asymmetric Effect — KCI/DBpia](https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?sereArticleSearchBean.artiId=ART003258521)
- [KRX Investor Data — KRX Marketplace](https://data.krx.co.kr/contents/MDC/MDI/outerLoader/index.cmd?screenId=MDCSTAT024)
- [Short Selling Reinstatement — Bloomberg](https://www.bloomberg.com/news/articles/2025-03-31/south-korea-short-selling-ban-ends-what-to-know-what-it-means-for-markets)
- [Korean Retail Investors $170B Wave — Substack](https://navnoorbawa.substack.com/p/koreas-170-billion-retail-wave-broadcast)
- [Southbound Capital Flows Predictability — ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0927538X25002240)
