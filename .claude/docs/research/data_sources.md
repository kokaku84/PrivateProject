# Korean Stock Data Sources & Integration Guide

## 1. Financial Data APIs for Korean Stocks

### pykrx
- GitHub: https://github.com/sharebook-kr/pykrx
- Source: Scrapes directly from KRX (Korea Exchange)
- Data available:
  - OHLCV (daily, historical)
  - Market cap, shares outstanding
  - Investor-type trading volume (기관/외국인/개인 net buy/sell)
  - 대차잔고 (short lending balance)
  - 공매도 (short selling volume and amount)
  - Sector/industry classification
- Limitation: Rate limits apply; not suitable for real-time tick data

### FinanceDataReader
- GitHub: https://github.com/FinanceData/FinanceDataReader
- Source: Multi-source aggregator (KRX, Yahoo Finance, FRED, etc.)
- Data available:
  - OHLCV for KOSPI/KOSDAQ stocks
  - Index data (KOSPI, KOSDAQ, sector indices)
  - US market data for global context
  - Macro indicators (exchange rate, interest rates)
- Strength: Unified interface, easy to use for historical analysis

### KIS (Korea Investment Securities) Open API
- GitHub: https://github.com/koreainvestment/open-trading-api
- Data available:
  - Real-time quotes and orderbook
  - 수급 data (institutional/foreign/retail flows)
  - Order execution (BUY/SELL via API)
  - Historical OHLCV
- Architecture: Strategy builder (YAML config) → backtester → live signal pipeline
- Rate-limited by KRX to prevent overload

### KRX Data Marketplace
- URL: https://data.krx.co.kr
- Official source for all KRX market data
- Provides: full historical data, investor type breakdown, derivatives data
- Access: Some free, some subscription-based

### iTick / Korea Stocks API
- Real-time quotes and historical data access
- Blog: https://blog.itick.org/en/stock-api/korean-stock-api-integration-guide-realtime-historical-data

## 2. Institutional/Foreign Investor Flow Data (수급)

### Data Fields Available
- 기관 순매수 (Institutional net buy): daily aggregate of all institutional investors
- 외국인 순매수 (Foreign net buy): daily aggregate of all foreign investors
- 개인 순매수 (Retail net buy): daily aggregate of individual investors
- 프로그램 매매: Program trading (arbitrage + non-arbitrage)
- Investor sub-types: pension fund, insurance, bank, trust, private equity

### Signal Interpretation for Swing Trading
- **외국인 순매수 3일 연속**: Strong bullish signal (foreign = smart money in Korean market)
- **기관 + 외국인 동시 순매수**: Highest conviction entry signal
- **개인만 순매수 (retail only buying)**: Caution — may be momentum chasing not supported by smart money
- **외국인 순매도 지속 (foreign selling)**: Bearish — avoid or reduce position
- **기관 순매수 + 외국인 중립**: Moderate bullish — institutional support present

### Academic Evidence
- Foreign investors act as skilled arbitrageurs with consistent return-predictive power
- Institutional investors in Korea lack return predictive power (unlike US market)
- Individual investors = noise traders, create exploitable anomalies

### pykrx Code Pattern
```python
from pykrx import stock

# Get investor type trading data for a ticker
df = stock.get_market_trading_value_by_investor(
    fromdate="20240101",
    todate="20240131",
    ticker="005930",  # Samsung Electronics
    on="순매수"  # net buy
)
# Returns: 기관합계, 외국인합계, 개인 columns
```

## 3. Short Selling Data (공매도 / 대차잔고)

### Data Available
- **대차잔고 (Stock Lending Balance)**: Total shares lent for short selling purposes
  - High 대차잔고 relative to float = high short interest
  - Record 180T KRW total as of late 2025
- **공매도 잔고 (Short Selling Balance)**: Active short position outstanding
  - KOSPI end-Oct: 12.46T KRW (+9% in one month)
  - KOSDAQ end-Oct: 5.3T KRW (+14% in one month)
- **공매도 거래량/금액**: Daily short selling volume and value

### Regulatory Context
- Short selling BAN: November 2023 – March 31, 2025 (17-month ban)
- **Full reinstatement: March 31, 2025** — normal short data tracking resumed
- Short selling reinstated means: 대차잔고 data is now meaningful again for signal generation

### Contrarian Signal Use
- Rapidly rising 대차잔고 + bullish catalyst = potential short squeeze setup
- Declining 대차잔고 = short covering = bullish tailwind
- Extreme 대차잔고 (>5% of float) = high squeeze potential if sentiment shifts

### pykrx Short Data
```python
# Get short selling data
df = stock.get_shorting_balance_by_date(
    fromdate="20250401",
    todate="20250501",
    ticker="005930"
)
# Returns: 공매도잔고, 주식잔고, 공매도비율 columns
```

## 4. Earnings & Fundamental Data Integration

### DART (전자공시시스템) Integration
- URL: https://dart.fss.or.kr
- API available for earnings filings, major disclosures
- KRX MCP Server (jjlabsio) combines KRX + DART data
- Data: quarterly earnings, PER, PBR, ROE, debt ratios

### Earnings Momentum for Swing Timing
- Earnings surprise (actual vs consensus) = catalyst for multi-day swing
- Post-earnings drift: stocks that beat estimates often continue rising for 5-10 days
- Pre-earnings: avoid entering unless strong technical setup (gap risk too high)

### PER/PBR Relative to Sector
- Buy: PER < sector average + strong momentum = value + momentum combo
- Avoid: PER > 2× sector average in sideways market (expensive without catalyst)

## 5. News & Sentiment Data

### Available Sources
- DART filings: official regulatory disclosures (major contracts, equity issuance)
- Korean financial news APIs: limited; mostly scraping required
- Social sentiment: 네이버 금융 discussion volume as sentiment proxy
- Government policy announcements: W150T growth fund = multi-year sector tailwind

### Practical Integration
- Scan DART for major contract announcements (수주공시): strong 1-3 day catalyst
- Government policy news (산업부, 금융위): sector-level multi-week tailwind
- Earnings guidance: beat = buy next open, miss = avoid

## 6. Alternative Data for Korean Stocks

### Data Types
- Shipping data: relevant for shipbuilding sector stocks
- Credit card spending: consumer discretionary sector proxy
- Export data (한국무역협회): semiconductor, battery export volumes = sector health
- Power consumption: semiconductor fab activity proxy

### Government/Macro Data
- Bank of Korea (한국은행): interest rate decisions, GDP, CPI
- Exchange rate (USD/KRW): weak KRW = headwind for domestic consumption, tailwind for exporters
- FII flow (외국인 자금): cumulative foreign buying/selling in KOSPI

## 7. Recommended Data Stack for Swing AI

### Minimum Viable Data Set
1. **pykrx**: Daily OHLCV + 수급 (기관/외국인/개인) + 대차잔고
2. **FinanceDataReader**: Macro data (exchange rate, KOSPI index, sector indices)
3. **DART API**: Earnings and major disclosure alerts (optional but high value)

### Optimal Data Pipeline
```
pykrx (daily OHLCV + 수급) 
  → Technical indicators (RSI, MACD, BB, ADX, volume ratio)
  → 수급 signal (foreign/institutional net buy score)
  → Composite score = technical (60%) + 수급 (40%)
  → Filter by: ADX regime, minimum 거래대금, no upper/lower limit hits
  → Rank universe by composite score
  → Top N stocks = candidate swing entries
```

### Data Freshness Requirements
- Daily close data: available after 18:00 KST
- 수급 data: available after market close (18:00-19:00 KST)
- 대차잔고: updated next morning (T+1)
- DART filings: real-time during market hours

## Sources
- [pykrx GitHub](https://github.com/sharebook-kr/pykrx)
- [FinanceDataReader GitHub](https://github.com/FinanceData/FinanceDataReader)
- [KIS Open Trading API](https://github.com/koreainvestment/open-trading-api)
- [KRX Data Marketplace](https://data.krx.co.kr)
- [Korea Stocks API Guide (iTick)](https://blog.itick.org/en/stock-api/korean-stock-api-integration-guide-realtime-historical-data)
- [DART & KRX MCP Server](https://fastmcp.me/MCP/Details/1279/korean-stock-market-dart-krx)
- [Korean Stock Analyzer MCP](https://github.com/Mrbaeksang/korea-stock-analyzer-mcp)
- [KOSPI Short Selling Record (BigGo)](https://finance.biggo.com/news/A_KOCp4BaoGGrU-IqDEE)
- [Short Selling Reinstatement (Korea.net)](https://www.korea.net/Government/Briefing-Room/Press-Releases/view?articleId=84220)
- [Institutional Investors Korea (MDPI)](https://www.mdpi.com/2071-1050/12/4/1420)
