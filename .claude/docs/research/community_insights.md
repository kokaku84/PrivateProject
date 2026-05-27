# Korean Investor Community Practices & Retail Trading Insights

## 1. Korean Stock Community Platforms

### Major Platforms
- **네이버 금융 (Naver Finance)**: Largest stock discussion community; retail sentiment is heavily theme-driven
- **증권플러스 (StockPlus)**: Mobile-first; real-time chat with 종목토론실 (stock discussion rooms)
- **카카오페이증권**: Integrated with KakaoTalk; retail-friendly interface
- **키움영웅문 (Kiwoom HerosMTS)**: Most popular HTS among active retail traders; provides real-time 수급 data

### Community Behavior Patterns
- Retail traders in Korea heavily follow "테마주" (theme stocks): 반도체, 2차전지, 바이오, 방산, AI
- Theme rotation is extremely rapid — a single news headline can shift entire sector within a day
- KOSDAQ small-caps: 20-30% single-session moves common during theme surges
- "개미투자자" (individual/retail investors): 55.7-70% of total KOSPI volume, highest retail penetration globally

## 2. Common Swing Entry Setups in Korean Trading Community

### Most Discussed Setups
1. **눌림목 매수 (Pullback Buy)**: Buy on 3-5% dip after initial breakout; entry at 5-day or 20-day MA support
2. **거래량 돌파 (Volume Breakout)**: Buy when daily volume exceeds 3× 20-day average; signals institutional entry
3. **기관/외국인 순매수 추종 (Follow Smart Money)**: Buy when foreign or institutional investors show 3+ consecutive net buy days
4. **지지선 반등 (Support Bounce)**: Buy at key support (prior high, 20-day MA, 60-day MA)
5. **상한가 따라잡기 (Upper-Limit Chase)**: Buy stock that hit +30% limit; wait for next-day gap-up (high risk)

### Entry Filters Used by Korean Retail Traders
- Check 수급 (supply/demand): at least 외국인 or 기관 순매수 on entry day
- Confirm 거래대금 (trading value) > certain threshold (e.g., 50억+)
- Look for 양봉 (bullish candle) on entry day
- Avoid stocks with high 대차잔고 (short lending balance) unless confirmed squeeze setup

## 3. Korean Brokerage APIs & Data

### KIS (한국투자증권) Open API
- GitHub: koreainvestment/open-trading-api
- Provides: real-time quotes, order book, 수급 data, historical OHLCV
- Strategy builder with YAML config → backtest → live signal pipeline
- Rate-limited by KRX to prevent market overload; DQN-based systems documented

### Kiwoom (키움증권) API
- Most widely used by Korean retail algo traders
- Provides: real-time tick data, 기관/외국인/개인 order flow, 대차잔고
- Python wrapper (pykiwoom) available

### Data Available via Korean Brokerages
- Real-time orderbook (호가창): bid/ask depth
- 수급 데이터: institutional, foreign, retail net buy/sell by day
- 프로그램 매매: program trading flow (buy/sell pressure from algorithms)
- 대차잔고: short selling lending balance by ticker
- 공매도 잔고: short interest ratio

## 4. HTS/MTS Data (Korean-Specific)

### Real-Time Data Available
- **수급 (Supply/Demand)**: 기관(institutional) / 외국인(foreign) / 개인(retail) net buy/sell
- **프로그램 매매**: arbitrage + non-arbitrage program trading flows
- **투자자별 매매동향**: Breakdown by investor type (pension funds, insurance, banks, etc.)
- **대차잔고**: Stock lending balance — proxy for short interest
- **공매도**: Active short selling data (reinstated March 31, 2025 after 17-month ban)

### Signal Interpretation
- 외국인 순매수 3일 연속 (Foreign net buy 3 consecutive days): Strong bullish signal
- 기관 순매수 + 외국인 순매수 동시 (Both institutional + foreign buying): Highest conviction signal
- 대차잔고 급증 (Short interest surge): Potential squeeze if stock has bullish catalyst
- 공매도 잔고 감소 (Declining short interest): Short covering = bullish tailwind

## 5. Korean Market Seasonal Patterns

### Turn-of-Month Effect (Academically Confirmed)
- First and last trading days of each month: highest positive returns in KOSPI
- First 3 trading days of new month: consistently positive average returns
- Mechanism: retail/institutional rebalancing flows

### Empirical Monthly Patterns (General)
- January: "January Effect" — small-caps tend to outperform
- April-May: Dividend season; blue-chips relatively stable
- July-August: Earnings season volatility; KOSDAQ themes surge
- October-November: Global risk-off often hits KOSPI hard (foreign selling)
- December: Year-end window dressing by institutional funds

### Regime Test Months (from project's regime_test_months.md)
- BEAR: 2023-10, 2024-01, 2024-11
- BULL: 2024-06, 2023-11, 2024-03
- SIDEWAYS: 2024-07, 2024-04, 2023-07

## 6. Sector Rotation Patterns

### Current 2024-2025 Dominant Themes
- **Semiconductor / AI Memory**: Samsung Electronics, SK Hynix — world-leading KOSPI rally driver
  - Foreign flows rotating INTO memory chip names specifically
  - US-listed Korea ETFs seeing outflows; memory-chip ETFs seeing inflows
- **AI Platform**: Data center, power equipment, networking (LS Electric, HD Hyundai Electric)
- **Defense (방산)**: Hanwha Aerospace, Korean Aerospace — geopolitical tailwind
- **Shipbuilding (조선)**: HD Hyundai Heavy, Samsung Heavy — LNG carrier demand
- **Battery (2차전지)**: LG Energy Solution, Samsung SDI, POSCO Future M — EV cycle

### Sector Rotation Cycle
1. Semiconductor leads → AI platform follows
2. Battery peaks → rotation to defense/shipbuilding
3. Biotech (바이오): counter-cyclical, surges when tech/semis consolidate
4. Government policy sectors: announced W150T growth fund targeting AI chips, batteries, renewable energy

### Rotation Signal
- Watch foreign flow rotation: concentrated sector buying → rotation signal for next sector
- Theme exhaustion: volume declines on continued price push = distribution, rotate out

## 7. Common Mistakes Korean Swing Traders Make

### Top Mistakes
1. **Chasing 상한가 (Upper-limit stocks)**: Buying after +30% day; gap-fill risk is severe
2. **Ignoring 수급**: Trading purely on technicals without checking 기관/외국인 flow
3. **Holding through earnings without hedging**: Korean earnings surprises = extreme gap moves
4. **Over-concentration in single theme**: Retail traders pile into same theme simultaneously
5. **Ignoring 대차잔고**: High short interest without squeeze catalyst = continued pressure
6. **Using leverage on volatile KOSDAQ stocks**: 2× leveraged ETFs amplify losses dramatically

### Avoidance Strategies
- Always check 수급 before entry: minimum neutral, prefer net positive
- Size smaller on KOSDAQ theme plays (higher volatility)
- Set hard stop-loss: Korean stocks can hit -30% limit in single session
- Avoid entering stocks with declining 거래대금 (falling trading value = fading interest)

## Sources
- [Korean Stock Market Trading Journal](https://journalplus.co/markets/korean-stock-market-journal/)
- [KOSPI rebounds on retail inflow - Korea Times](https://www.koreatimes.co.kr/economy/others/20260513/kospi-rebounds-as-retail-investor-inflow-offsets-foreign-selling)
- [Market Participants Korean Market (ScienceDirect)](https://www.sciencedirect.com/science/article/abs/pii/S0927538X24003743)
- [Institutional Investors Korean Market (MDPI)](https://www.mdpi.com/2071-1050/12/4/1420)
- [KIS Open Trading API (GitHub)](https://github.com/koreainvestment/open-trading-api)
- [KOSPI Seasonals (TradingView)](https://www.tradingview.com/symbols/TVC-KOSPI/seasonals/)
- [KOSPI Surpasses 7500 - BigGo Finance](https://finance.biggo.com/news/A_KOCp4BaoGGrU-IqDEE)
- [Korean Sector Rotation 2025 (KED Global)](https://www.kedglobal.com/korean-stock-market/newsView/ked202512180006)
- [Foreign Capital into Korean Chipmakers (Seoul Economic Daily)](https://en.sedaily.com/news/2026/05/10/foreign-capital-flocks-to-korean-chipmakers-exits-broad)
