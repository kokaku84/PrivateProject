# Korean Brokerage APIs and Data Infrastructure

## Source: WebSearch research compilation (May 2026)

---

## 1. KIS (Korea Investment & Securities) Developer API

### Overview
- Official REST + WebSocket API from Korea Investment & Securities
- GitHub: https://github.com/koreainvestment/open-trading-api
- Supports: LLM-based automation + Python developer integration
- Python SDK available with comprehensive sample code

### Available Endpoints (Key)
```
Market Data:
- GET /uapi/domestic-stock/v1/quotations/inquire-price          # Real-time quote
- GET /uapi/domestic-stock/v1/quotations/inquire-daily-price    # Historical OHLCV
- GET /uapi/domestic-stock/v1/quotations/foreign-institution-total  # 수급 data ★

Trading:
- POST /uapi/domestic-stock/v1/trading/order-cash              # Buy/sell order
- GET /uapi/domestic-stock/v1/trading/inquire-balance          # Account balance

Market Info:
- GET /uapi/domestic-stock/v1/quotations/inquire-investor-time-by-market  # Investor breakdown
```

### 수급 Data Availability
- **Daily institutional + foreign net buy/sell**: Available for previous trading day (T-1)
- **Intraday estimate**: Available during market hours (updated every 30 min)
- **Breakdown**: 금융투자, 보험, 투신, 사모, 은행, 기타금융, 연기금, 기관합계, 외국인합계, 기타법인, 개인

### Rate Limits
- 20 requests/second for market data
- 1 request/second for order endpoints
- OAuth2 access token expires: 1 day (auto-refresh needed)

### Authentication
```python
import requests

def get_kis_token(app_key: str, app_secret: str) -> str:
    url = "https://openapi.koreainvestment.com:9443/oauth2/tokenP"
    headers = {"content-type": "application/json"}
    body = {
        "grant_type": "client_credentials",
        "appkey": app_key,
        "appsecret": app_secret
    }
    resp = requests.post(url, headers=headers, json=body)
    return resp.json()["access_token"]
```

---

## 2. Kiwoom Securities OpenAPI

### Overview
- Windows COM-based API (requires Kiwoom HTS installed)
- Python wrapper: pykiwoom (GitHub: sharebook-kr/pykiwoom)
- Alternative: KOAPY library (more Pythonic)
- Limitation: Windows only, requires physical HTS login

### Data Available
```python
# Historical OHLCV (TR: opt10081)
# - Daily OHLCV data for any Korean stock
# - Depth: Up to 600 trading days (approximately 2.4 years)
# - Adjusted for splits, dividends

# Investor type trading (TR: opt10059)
# - Daily institutional/foreign/retail net buy/sell
# - Same day (T+0) available during market hours

# Real-time tick data
# - Via real-time event subscription
# - Requires COM event loop
```

### Data Depth
- OHLCV history: ~600 days via single TR call (can chain for more)
- Reliable: Official HTS connection, same data as retail clients see
- Limitation: Cannot exceed 1 request/second; daily call limit applies

### pykiwoom Sample
```python
from pykiwoom.kiwoom import Kiwoom

kiwoom = Kiwoom()
kiwoom.CommConnect()  # Opens login window

# Get historical data
df = kiwoom.block_request("opt10081",
    종목코드="005930",    # Samsung Electronics
    기준일자="20241231",
    수정주가구분=1,        # Adjusted prices
    output="주식일봉차트조회",
    next=0
)
```

---

## 3. pykrx Library

### Overview
- Pure Python scraper of KRX (Korea Exchange) and Naver Finance
- GitHub: https://github.com/sharebook-kr/pykrx
- Installation: `pip install pykrx`
- No account required — completely free

### Data Coverage
```python
import pykrx.stock as stock
import pykrx.bond as bond

# OHLCV (KOSPI, KOSDAQ, ETF)
df = stock.get_market_ohlcv_by_date("20240101", "20241231", "005930")

# 수급 (Investor breakdown — MOST VALUABLE)
df_inv = stock.get_market_trading_value_by_investor(
    "20240101", "20241231", "005930", detail=True
)
# Columns: 금융투자, 보험, 투신, 사모, 은행, 기타금융, 연기금등, 기관합계, 외국인합계, 기타법인, 개인

# Fundamentals (PER, PBR, EPS, BPS, DIV, DPS)
df_fund = stock.get_market_fundamental_by_date("20240101", "20241231", "005930")

# Short selling
df_short = stock.get_shorting_investor_value_by_date("20240101", "20241231", "005930")

# Market cap
df_cap = stock.get_market_cap_by_date("20240101", "20241231", "005930")

# All KOSPI tickers
tickers = stock.get_market_ticker_list(market="KOSPI")
# All KOSDAQ tickers
tickers_kq = stock.get_market_ticker_list(market="KOSDAQ")
```

### Rate Limiting Best Practices
```python
import time

def fetch_with_throttle(tickers: list, delay: float = 0.5) -> dict:
    """Fetch data with rate limiting to avoid KRX blocking"""
    results = {}
    for ticker in tickers:
        try:
            results[ticker] = stock.get_market_ohlcv_by_date(
                "20240101", "20241231", ticker
            )
            time.sleep(delay)  # 0.5s delay between requests
        except Exception as e:
            print(f"Failed {ticker}: {e}")
            time.sleep(2.0)  # Longer pause on error
    return results
```

### Known Weaknesses
- Website structure changes → library may break (happened 3+ times historically)
- Rate limiting: Too many requests → IP block from KRX/Naver
- Data gaps: Some delisted stocks may have incomplete history
- Batch downloads: Always throttle to avoid blocks

---

## 4. FinanceDataReader

### Overview
```python
import FinanceDataReader as fdr

# Korean stocks
df = fdr.DataReader("005930", "2024-01-01", "2024-12-31")

# US market data
sp500 = fdr.DataReader("US500", "2024-01-01", "2024-12-31")
soxx = fdr.DataReader("SOXX", "2024-01-01", "2024-12-31")

# Korean indices
kospi = fdr.DataReader("KS11", "2024-01-01", "2024-12-31")
kosdaq = fdr.DataReader("KQ11", "2024-01-01", "2024-12-31")
vkospi = fdr.DataReader("KS200V", "2024-01-01", "2024-12-31")
```

### Advantages Over pykrx
- More stable (aggregates multiple sources)
- US + Korean integrated (no separate library needed)
- VKOSPI data available
- No 수급 data (pykrx needed for investor flow)

---

## 5. KRX Official Data

### Available at data.krx.co.kr
- **Daily market data**: All OHLCV, volume, market cap
- **Investor trading data**: 투자자별 순매수 상위종목 (top net buy by investor type)
- **Short selling data**: Daily short volume and balance by stock
- **Index composition**: Current KOSPI 200, KOSDAQ 150 components
- **ETF data**: NAV, holdings, creation/redemption

### Short Selling Download
- Available: Stock-by-stock daily short selling volume and 대차잔고
- Format: CSV download (manual or API)
- Endpoint via pykrx: `get_shorting_investor_value_by_date()`

### Options Data
- KOSPI 200 options: Highly liquid (one of world's most traded)
- Individual stock options: Limited — only major stocks (Samsung, SK Hynix, POSCO, etc.)
- Options data available via KIS API or separate KRX download

---

## 6. DART (Financial Supervisory Service) Data

### Overview
- URL: https://englishdart.fss.or.kr/
- Korea's equivalent of SEC EDGAR
- All public company filings: annual reports, quarterly reports, material events

### Available Financial Data
```python
import requests

# DART OpenAPI (requires free registration for API key)
BASE_URL = "https://opendart.fss.or.kr/api"

def get_financial_statements(corp_code: str, year: str, quarter: str) -> dict:
    """Fetch XBRL financial statements from DART"""
    url = f"{BASE_URL}/fnlttSinglAcnt.json"
    params = {
        "crtfc_key": DART_API_KEY,
        "corp_code": corp_code,
        "bsns_year": year,
        "reprt_code": quarter  # 11013=Q1, 11012=H1, 11014=Q3, 11011=Annual
    }
    resp = requests.get(url, params=params)
    return resp.json()

# Key financials available:
# EPS (earnings per share)
# BPS (book value per share)
# Sales, Operating Income, Net Income
# Debt ratio, ROE, ROA
```

### Earnings Announcement Timing
- Korean companies: Quarterly earnings (3, 6, 9, 12 months)
- Announcement timing: Usually 45-60 days after quarter end
- Q4 (annual): Usually February-March
- Q1: Usually May
- Q2: Usually August
- Q3: Usually November
- Pre-announcement: Some companies pre-announce (잠정실적) which is trading signal

### Shareholder Change Filings (5% Rule)
- Any investor reaching 5% ownership must file within 5 days
- Significant institutional accumulation visible here
- Available via DART search: "주식등의대량보유상황보고서"

---

## 7. Alternative Data for Korean Stocks

### Naver News Sentiment
- Naver Finance news: Available for each stock ticker
- Sentiment proxy: Count of positive vs negative news articles
- Python: Use requests + BeautifulSoup to scrape Naver Finance news
- Limitation: No official API; scraping may be blocked

### Kakao Finance Data
- Less commonly used for algorithmic trading
- Mobile-first platform; limited API access

### Credit Card Spending Data
- Some Korean data vendors (KCB, NICE Information) provide consumer spending
- Sector-level spending data available commercially
- Not easily accessible for retail algorithmic traders

### Patent Filing Data (KIPRIS)
- KIPRIS (Korean Intellectual Property Rights Information Service)
- Patent filing rate as innovation proxy
- Niche signal; not commonly used in swing trading

---

## 8. Data Quality Issues in Korean Market

### Stock Split/Merger Adjustment
- pykrx: Returns adjusted prices by default when `수정주가구분=1`
- KIS API: Adjusted prices available via parameter
- Issue: Reverse splits (감자) sometimes create data anomalies
- Solution: Always verify with visual chart inspection after major corporate actions

### Survivorship Bias
- pykrx includes delisted stocks (can query with specific ticker codes)
- However: Finding all historical delisted stocks is difficult
- Impact: Backtests using only currently listed stocks will show inflated returns
- Korean market: ~30-50 stocks delisted per year from KOSPI/KOSDAQ combined

### Delisting Events and Data Gaps
- Delisted stocks: Data stops on delisting date
- Gap risk: Position in stock that gets delisted → forced exit at potentially distressed prices
- DART provides delisting notifications (관리종목 → 상장폐지 process)

### Corporate Action Adjustments
- Rights issues (유상증자): Dilution adjusts historical prices down
- Stock dividends (무상증자): Price adjusted proportionally
- Spin-offs: Parent stock price drops on spin-off date
- pykrx handles most of these automatically with adjusted price flag

### 관리종목 and 투자위험종목
```python
# These are high-risk stocks to exclude from swing universe:
# 관리종목: Under KRX special supervision (potential delisting)
# 투자위험종목: Investment risk stocks (financial distress signal)
# 투자주의종목: Investment caution stocks

# Available via KRX:
df_admin = stock.get_market_ohlcv_by_date(..., market="KOSPI")
# Filter: Exclude tickers appearing in 관리종목 list
```

---

## Recommended Data Architecture for Current System

### Tier 1: Essential (Free)
```
pykrx:
  - Daily OHLCV for entire KOSPI/KOSDAQ universe
  - Daily 수급 (investor flow) by stock
  - Fundamentals (PER, PBR, EPS)
  - Short selling data

FinanceDataReader:
  - US market data (S&P500, SOXX, VIX)
  - VKOSPI
  - KOSPI/KOSDAQ index level
```

### Tier 2: Enhanced (Account Required)
```
KIS OpenAPI:
  - Real-time quotes (for live trading)
  - Order execution
  - Intraday 수급 estimates
  - Real-time tick data

DART API (free registration):
  - Earnings announcement dates
  - Financial statements
  - Material event filings
```

### Tier 3: Professional (Paid)
```
FnGuide / Quantiwise:
  - Professional-grade fundamental data
  - Analyst estimates and revisions
  - Sector classification
  - Credit card spending data
```

---

## Sources Referenced
- [pykrx — GitHub sharebook-kr](https://github.com/sharebook-kr/pykrx)
- [pykrx — PyPI](https://pypi.org/project/pykrx/)
- [KIS OpenAPI — GitHub koreainvestment](https://github.com/koreainvestment/open-trading-api)
- [pykiwoom — GitHub sharebook-kr](https://github.com/sharebook-kr/pykiwoom)
- [DART Official](https://englishdart.fss.or.kr/)
- [KRX Data Marketplace](https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd)
- [Korean Stock API Guide — iTick](https://blog.itick.org/en/stock-api/korean-stock-api-integration-guide-realtime-historical-data)
- [DART + KRX MCP Server](https://fastmcp.me/MCP/Details/1279/korean-stock-market-dart-krx)
