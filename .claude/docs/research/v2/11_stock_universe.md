# Korean Stock Selection Universe

## Source: WebSearch research compilation (May 2026)

---

## 1. Universe Definition Approaches

### Market Coverage Options
| Universe | Stocks | Pros | Cons |
|----------|--------|------|------|
| KOSPI 200 only | 200 | Highly liquid, institutional-quality | Misses KOSDAQ growth |
| Full KOSPI | 880+ | Broader opportunity | Many illiquid small-caps |
| KOSPI + KOSDAQ 150 | 350 | Good balance | Still misses mid-KOSDAQ |
| KOSPI + Full KOSDAQ | 2,400+ | Maximum opportunity | Many manipulated stocks |

**Recommended for swing trading**: KOSPI (all) + KOSDAQ (filtered by liquidity)

### Minimum Thresholds (Research-Backed)

**Market Cap:**
- Minimum: 500억 KRW (some liquidity)
- Recommended: 1,000억 KRW (reliable fills)
- Preferred: 3,000억 KRW+ (institutional-grade)
- For test mode (100k KRW/AI): Any size works (order too small to impact market)

**Daily Trading Value (거래대금):**
- Absolute minimum: 5억 KRW/day
- Recommended: 10억 KRW/day
- Preferred: 30억 KRW/day (enough liquidity for meaningful swing entries)
- Institutional-grade: 100억 KRW/day

**Price:**
- Minimum: 3,000 KRW (avoids penny stocks and manipulation)
- Maximum for test mode: 100,000 KRW (allows 1+ shares with 100k KRW capital)
- Maximum for production: 300,000 KRW (per CLAUDE.md spec)

### Current System Price Constraints (from CLAUDE.md)
- Stocks above 100k KRW (e.g., Samsung 190k): Trigger 1-share buy
- Stocks above 300k KRW (e.g., SK Hynix historically): Rejected
- These constraints arise from test mode capital (100k KRW per AI)
- In production mode: Capital per AI = 3.5M KRW → wider price range acceptable

---

## 2. Dynamic Universe vs Static Universe

### Monthly Rebalancing Protocol
```python
def update_universe_monthly(as_of_date: str) -> list:
    """Update stock universe on first trading day of each month"""
    all_tickers = get_all_krx_tickers(market=["KOSPI", "KOSDAQ"])
    
    filtered = []
    for ticker in all_tickers:
        # Check 20-day average trading value
        avg_value = get_avg_trading_value(ticker, days=20, as_of=as_of_date)
        if avg_value < MIN_DAILY_TRADING_VALUE:
            continue
        
        # Check market cap
        mktcap = get_market_cap(ticker, as_of=as_of_date)
        if mktcap < MIN_MARKET_CAP:
            continue
        
        # Check price range
        price = get_close_price(ticker, as_of=as_of_date)
        if price < MIN_PRICE or price > MAX_PRICE:
            continue
        
        # Exclude 관리종목, 투자위험종목
        if is_special_supervision(ticker):
            continue
        
        filtered.append(ticker)
    
    return filtered
```

### IPO Consideration Period
- Newly listed stocks (IPO): Exclude for first **60 trading days**
- Rationale: IPO pricing is often distorted; lockup expiration creates selling pressure
- After 60 days: Include if meets liquidity/price criteria

### Delisting Risk Management
- Monitor DART for 관리종목 designation
- Flag stocks added to 관리종목 → immediate exclusion from universe
- Pre-emptive exclusion: Any stock with > 3 consecutive quarters of operating loss + below-threshold equity

---

## 3. Sector Distribution in Korean Market

### KOSPI Sector Composition (Approximate 2024-2025)
| Sector | KOSPI Weight | Swing Characteristics |
|--------|-------------|----------------------|
| IT/Semiconductor | ~30% | High beta, high momentum, SOXX correlated |
| Finance | ~15% | Moderate, rate-sensitive, lower volatility |
| Consumer Staples | ~10% | Defensive, low swing potential |
| Materials/Chemical | ~10% | Cyclical, moderate swing |
| Healthcare/Pharma | ~8% | High volatility, news-driven |
| Energy/Utilities | ~7% | Low swing potential |
| Battery/EV | ~8% | High momentum, theme-driven |
| Others | ~12% | Mixed |

### Best Sectors for Swing Trading
Ranked by swing potential (2024-2025 evidence):

1. **Semiconductor (반도체)**: Highest momentum, SOXX correlation provides signal
   - Samsung (005930), SK Hynix (000660), 한미반도체 (042700)
   - Best in: BULL regime, AI theme active

2. **Battery/EV (2차전지)**: High volatility, theme-driven cycles
   - LG에너지솔루션 (373220), 삼성SDI (006400), POSCO홀딩스 (005490)
   - Best in: BULL regime, EV adoption news

3. **Defense (방산)**: Geopolitical events drive moves
   - 한화에어로스페이스 (012450), 현대로템 (064350)
   - Less regime-dependent; news-driven

4. **Nuclear Power (원전)**: 2025's standout sector (+320% for some stocks)
   - Doosan Enerbility (034020), Hyosung Heavy (298040)

5. **Finance**: Stable, lower volatility — better for SIDEWAYS strategies
   - KB금융 (105560), 신한지주 (055550)

---

## 4. Stock Characteristics for Swing Trading

### Float (유동주식비율) Requirements
- Minimum float: 20% (avoid tightly held stocks with illiquid float)
- Preferred float: 40%+ (plenty of shares for institutional buying)
- Low float stocks: Higher volatility but also higher manipulation risk

### Foreign Ownership Ratio Impact
- High foreign ownership (> 30%): More correlated with global markets → SOXX/VIX reactive
- Low foreign ownership (< 5%): More domestically driven → 수급 analysis more important
- Optimal for swing: 10-30% foreign ownership (both global and domestic signals apply)

### Analyst Coverage
- 3+ analyst coverage: Better price discovery, less manipulation risk
- 0-2 analysts: Higher manipulation risk, avoid for systematic swing

### Institutional Ownership
- NPS/pension ownership > 5%: Provides floor support (NPS defends positions)
- High institutional ownership: Lower volatility, more predictable behavior
- Zero institutional ownership: Higher manipulation risk

---

## 5. Problematic Stocks to Exclude

### 투기주 (Speculative Stocks)
Detection criteria (algorithmic):
```python
def is_speculative(ticker: str, data: dict) -> bool:
    """Flag potentially manipulated/speculative stocks"""
    flags = []
    
    # Extreme volatility vs fundamentals
    if data['beta'] > 3.0:
        flags.append("extreme_beta")
    
    # Very low market cap with high volume (manipulation signal)
    if data['market_cap'] < 500e8 and data['rvol'] > 5.0:
        flags.append("low_cap_high_volume")
    
    # PER > 500 or negative PER (speculative valuation)
    if data['per'] > 500 or data['per'] < 0:
        flags.append("speculative_valuation")
    
    # Trading volume > 30% of market cap (extreme turnover)
    if data['daily_value'] > data['market_cap'] * 0.30:
        flags.append("extreme_turnover")
    
    return len(flags) >= 2  # Two or more flags = exclude
```

### 작전주 (Manipulated Stocks) — Algorithmic Detection
Warning signs (not definitive, but flag for exclusion):
- Volume spike > 10× average with no news catalyst
- Price gap > 15% on no material news
- Very high retail ownership (> 90% 개인) + sudden volume surge
- Consecutive upper limit (상한가) moves

### DART Special Supervision
```python
EXCLUDE_CATEGORIES = [
    "관리종목",      # Special supervision → potential delisting
    "투자위험종목",   # Investment risk designation
    "투자주의종목",   # Investment caution
    "불성실공시법인", # Poor disclosure record
]
```

### Leveraged ETFs (from CLAUDE.md — Absolute Rule)
```python
BLOCKED_LEVERAGED_ETFS = [
    "252670",  # KODEX 200 선물인버스2X
    "252710",  # KODEX 레버리지 (2× leverage)
    "233740",  # KODEX 코스닥150레버리지
    "122630",  # KODEX 레버리지
    # etc. — any 2× or higher leverage product
]
# This is an absolute rule per system architecture — no exceptions
```

---

## 6. ETF and Fund Flow Effects

### KOSPI 200 Rebalancing
- Semi-annual: June and December reconstitution
- Stocks added: Buy pressure 1-2 weeks before effective date
- Stocks removed: Sell pressure 1-2 weeks before effective date
- Swing strategy: Monitor KRX announcements of KOSPI 200 changes
  - Buy predicted additions 2-3 weeks early → sell on inclusion day

### Active Fund Holdings
- Available from DART (large shareholder filings)
- Some FnGuide/Quantiwise products provide fund holdings data
- Not easily accessible for retail algorithmic traders without paid subscription

### ETF Flow Impact on Individual Stocks
- KODEX 200 (069500) rebalancing flows: Predictable buying in KOSPI 200 members
- Sector ETFs (KODEX 반도체, KODEX 2차전지): Creates correlated buying in sector
- When sector ETF has large inflow → all sector members benefit (even weaker companies)

---

## 7. Korean Market Cap Tiers — Swing Characteristics

### Large Cap (시총 10조+ KRW)
- Examples: Samsung (350조+), SK Hynix (100조+), LG에너지솔루션 (80조+)
- Characteristics:
  - Highly liquid (100억+/day trading value)
  - Correlated with global indices
  - Slower percentage moves (5-10% typical swing)
  - Institutional dominance → cleaner 수급 signals
  - Best for: HunterAI (momentum), StatisticalAI (quantitative)

### Mid Cap (1조-10조 KRW)
- Primary sweet spot for swing trading
- Characteristics:
  - Good liquidity (10-100억/day)
  - Meaningful percentage moves (10-20% swing possible)
  - Mix of institutional and retail
  - Best risk-adjusted swing returns (research consensus)
  - Best for: SwingAI (5-10 day holds)

### Small Cap (< 1조 KRW)
- Higher risk, higher potential
- Characteristics:
  - Lower liquidity (< 10억/day for very small)
  - Large percentage moves possible (20-50%+)
  - Retail-dominated → higher manipulation risk
  - 작전주 risk higher
  - Best for: Theme momentum plays only; limit to 10-20% of portfolio

### KOSDAQ Growth Stocks
- Technology-oriented, smaller companies
- Characteristics:
  - High beta (2-4× KOSPI volatility)
  - Theme-driven (바이오, AI, 게임)
  - Retail 60-70% of volume
  - Themes exhaust in 3-5 sessions
  - Best for: EmotionalAI (sentiment-driven), HunterAI (volume breakout)

### Which Tier Has Best Risk-Adjusted Swing Returns?
Academic and practical evidence points to **mid-cap (1조-10조)**:
- Sufficient liquidity for algorithmic trading
- Enough analyst coverage for price discovery
- Still large enough for 수급 to matter
- Less susceptible to manipulation than small-cap
- Less correlated to SOXX/global macro than large-cap → more independent alpha

---

## Recommended Universe for Current System

### Test Mode Universe (100k KRW per AI)
```
Criteria:
- Market cap: > 300억 KRW (lowered for test mode; price constraint already limits)
- Price: 3,000 - 100,000 KRW (affordable with 100k capital)
- Daily value: > 5억 KRW minimum
- Exclude: 관리종목, 투자위험종목
- Exclude: 2× leveraged ETFs (absolute rule)
- Universe size: ~400-600 stocks meeting criteria
```

### Production Mode Universe (3.5M KRW per AI)
```
Criteria:
- Market cap: > 1,000억 KRW (institutional-grade)
- Price: 3,000 - 300,000 KRW
- Daily value: > 30억 KRW
- Float: > 20%
- Analyst coverage: > 0 (at least 1 analyst)
- Exclude: 관리종목, 투자위험종목, 불성실공시법인
- Exclude: 2× leveraged ETFs
- Exclude: IPO stocks < 60 trading days old
- Universe size: ~300-400 stocks meeting criteria
```

---

## Sources Referenced
- [KOSPI Wikipedia](https://en.wikipedia.org/wiki/KOSPI)
- [Korean Tickers Screener](https://www.koreantickers.com/stocks)
- [Stock Analysis KOSDAQ List](https://stockanalysis.com/list/kosdaq-korea/)
- [Korean Stock Trading Journal — JournalPlus](https://journalplus.co/markets/korean-stock-market-journal/)
- [KOSPI Sector Performance 2025 — KED Global](https://www.kedglobal.com/korean-stock-market/newsView/ked202512180006)
- [Korean Retail Frenzy — Yahoo Finance](https://finance.yahoo.com/news/korean-retail-frenzy-triggers-harsh-123212304.html)
- [DART Official](https://englishdart.fss.or.kr/)
- [pykrx Universe Functions](https://github.com/sharebook-kr/pykrx)
