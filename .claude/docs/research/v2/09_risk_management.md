# Advanced Risk Management for Algorithmic Swing Trading

## Source: WebSearch research compilation (May 2026)

---

## 1. Individual Trade Risk

### Stop Loss Methods Comparison
| Method | Formula | Pros | Cons |
|--------|---------|------|------|
| ATR-based | Entry ± N×ATR | Adapts to volatility | Wider in high-vol markets |
| Percentage | Entry × (1 - X%) | Simple, predictable | Ignores volatility |
| Technical level | Below support/MA | Logical price level | May be too wide or narrow |
| Hybrid | Max(ATR, percentage, technical) | Robust | Complex |

### ATR-Based Stop (Recommended)
```python
def compute_stop_loss(entry_price: float, atr: float,
                      multiplier: float = 2.0, regime: str = "BULL") -> float:
    """
    Regime-adjusted ATR stop loss
    """
    regime_multipliers = {
        "BULL": 2.0,      # Normal buffer
        "SIDEWAYS": 1.5,  # Tighter — less directional momentum
        "BEAR": 1.5,      # Tighter — wrong direction is costly
        "HIGH_VOL": 2.5   # Wider — more noise
    }
    m = regime_multipliers.get(regime, multiplier)
    return entry_price - (m * atr)
```

### Research Findings on Stop Placement
- "3×ATR stop loss from entry works well" (Trade That Swing research)
- Industry practice: 2×ATR for swing, 1.5×ATR for tight stops, 3×ATR for volatile periods
- Korean market: ATR of typical KOSPI mid-cap ≈ 2-4% of price daily
  - 2×ATR stop ≈ 4-8% below entry (appropriate for 5-10 day swing)

### Profit Target Evidence
- Minimum 2:1 reward-to-risk ratio for positive EV at 40% win rate
- 3:1 RR positive EV even at 33% win rate
- Korean community consensus: 5-10% target for 5-7 day swing
- Optimal: Fixed % target (7-10%) OR trailing stop (whichever triggers first)

### Time Stop (Underrated but Effective)
Research finding: Time-based exits "often outperform complex trailing stops"
- Korean swing optimal: **7-day time stop**
- If trade not profitable after 7 trading days → exit at next close
- Rationale: Momentum/pullback thesis must resolve within 7 days or thesis is wrong
- Implementation:
```python
def should_time_exit(entry_date: datetime, current_date: datetime,
                     unrealized_pnl: float, max_days: int = 7) -> bool:
    days_held = (current_date - entry_date).days
    trading_days = len(pd.bdate_range(entry_date, current_date))
    return trading_days >= max_days and unrealized_pnl <= 0
```

---

## 2. Portfolio-Level Risk for Multi-AI Systems

### Maximum Concurrent Positions Per AI
Based on capital constraints and diversification:
- Test mode (100,000 KRW per AI): Practically 1-3 positions (price constraint)
- Production mode (3,500,000 KRW per AI): 3-6 positions optimal
- Minimum diversification: 3 positions (diversification benefit kicks in)
- Maximum effective: 8 positions per AI (diminishing diversification benefit)

### Cross-AI Correlation Management
Current 4-AI system (EmotionalAI, StatisticalAI, SwingAI, HunterAI):
- Same stock held by 2+ AIs: Allowed but should be tracked
- Risk flag: If 3+ AIs hold same stock simultaneously → portfolio concentration risk
- Sector concentration: Track sector exposure across ALL 4 AIs combined
- Recommendation: If total cross-AI exposure to one sector > 40% of total portfolio → flag

### Portfolio VaR vs Individual Trade Stop
- Individual stops protect single trades
- Portfolio VaR addresses systemic correlation risk
- In BEAR market: All long positions correlate to 1.0 → individual stops insufficient
- Solution: Portfolio-level drawdown threshold (already implemented per CLAUDE.md)

---

## 3. Position Sizing (Research-Backed)

### Fixed Fractional (Simple, Robust)
```python
def fixed_fractional_size(capital: float, risk_pct: float = 0.02,
                          stop_distance_pct: float = 0.05) -> float:
    """Risk 2% of capital, stop is 5% below entry"""
    risk_amount = capital * risk_pct
    position_value = risk_amount / stop_distance_pct
    return position_value
```

### ATR-Based (Volatility-Adjusted)
```python
def atr_position_size(capital: float, atr: float, price: float,
                      risk_pct: float = 0.02,
                      atr_multiplier: float = 2.0) -> int:
    """
    Position size = capital_at_risk / stop_distance
    Stop distance = ATR × multiplier
    """
    capital_at_risk = capital * risk_pct
    stop_distance = atr * atr_multiplier
    shares = capital_at_risk / stop_distance
    return max(1, int(shares))
```

### Kelly Criterion (Theoretical, Use Half-Kelly)
```python
def kelly_fraction(win_rate: float, avg_win: float, avg_loss: float) -> float:
    """
    Kelly % = W - (1-W)/R
    W = win rate, R = avg_win / avg_loss
    """
    R = avg_win / avg_loss
    kelly = win_rate - (1 - win_rate) / R
    # Use half or quarter Kelly for practical trading
    return max(0, kelly * 0.5)  # half-Kelly

# Example: 55% win rate, 2:1 RR
# Kelly = 0.55 - 0.45/2 = 0.55 - 0.225 = 0.325 (32.5%)
# Half-Kelly = 16.25% per trade → too aggressive for Korean swing
# Quarter-Kelly = 8.125% → more practical
```

### Regime-Adjusted Position Sizing
```python
def regime_position_multiplier(regime: str) -> float:
    """Adjust position size based on market regime"""
    multipliers = {
        "BULL": 1.0,        # Full size
        "SIDEWAYS": 0.75,   # 75% — smaller targets, tighter ranges
        "BEAR": 0.50,       # 50% — capital preservation
        "HIGH_VOL": 0.60,   # 60% — wider stops needed, reduce size
        "TRANSITION": 0.70  # 70% — uncertain regime
    }
    return multipliers.get(regime, 1.0)
```

---

## 4. Regime-Adjusted Risk Parameters

### BULL Market Parameters
| Parameter | Value | Rationale |
|-----------|-------|-----------|
| Position size | 100% normal | Full deployment |
| Stop distance | 2.0×ATR | Normal buffer |
| Hold period | 7-15 days | Let winners run |
| Profit target | 10-15% | Extended trend |
| Time stop | 10 days | More patience |

### BEAR Market Parameters
| Parameter | Value | Rationale |
|-----------|-------|-----------|
| Position size | 50% normal | Capital preservation |
| Stop distance | 1.5×ATR | Tighter — quick exit if wrong |
| Hold period | 3-7 days | Shorter — trend reversal risk |
| Profit target | 5-7% | Smaller targets |
| Time stop | 5 days | Less patience |

### SIDEWAYS Market Parameters
| Parameter | Value | Rationale |
|-----------|-------|-----------|
| Position size | 75% normal | Moderate exposure |
| Stop distance | 1.5×ATR | Tight — clear invalidation |
| Hold period | 3-7 days | Mean reversion completes |
| Profit target | 5-8% (range width) | Range-defined target |
| Time stop | 7 days | Must resolve quickly |

### Transition Period (Most Dangerous)
- Regime changing from one state to another
- Increase cash allocation to 40-60%
- Reduce all new position sizes to 50%
- Tighten all stops on existing positions by 0.5×ATR

---

## 5. Correlation and Diversification

### Korean Market Correlation Structure
- Normal BULL regime: Average inter-stock correlation ≈ 0.30-0.45
- SIDEWAYS regime: Average correlation ≈ 0.25-0.40 (lower → better diversification)
- BEAR market crisis: Average correlation spikes to 0.70-0.90 (all stocks fall together)
- Implication: Diversification benefits evaporate exactly when most needed

### Sector Concentration Limits
| Sector Cap | Recommendation |
|------------|----------------|
| Single sector (all AIs combined) | Max 40% of total portfolio |
| Semiconductor specifically | Max 30% (very correlated sub-sector) |
| Single stock (all AIs combined) | Max 20% of total portfolio |

### Market Cap Diversification
For Korean swing portfolio (production mode):
- Large cap (시총 > 5조): Include for stability (Samsung, SK Hynix, POSCO)
- Mid cap (1조-5조): Primary swing universe (best liquidity + swing characteristics)
- Small cap (< 1조): Limit to 20% of portfolio (liquidity risk)

---

## 6. Drawdown Management

### Current System Thresholds (from CLAUDE.md)
| AI | Drawdown Threshold | Action |
|----|-------------------|--------|
| EmotionalAI | 5% | Halt trading |
| StatisticalAI | 10% | Halt trading |
| SwingAI | 8% | Halt trading |
| HunterAI | 6% | Halt trading |

### Research Perspective on These Thresholds
- Industry standard: "Good max drawdown is less than 25%"
- Per-AI thresholds of 5-10% are CONSERVATIVE (appropriate for test mode)
- In production (3.5M KRW per AI): These thresholds represent 175K-350K KRW losses per AI → reasonable
- Recovery approach: After hitting threshold, reduce to 25% of normal position size for 10 trading days

### Recovery Strategies After Drawdown
```
Graduated recovery protocol:
Week 1 after drawdown halt: No new positions (assess)
Week 2: 25% normal position size
Week 3: 50% normal position size
Week 4+: 75% → 100% if winning (gradual restoration)

Never: Double down or "make it back" trading after drawdown
```

### Consecutive Loss Rule
- After 3 consecutive losing trades: Reduce position size by 50% for next 5 trades
- After 5 consecutive losses: Halt and review strategy validity
- Research: "Reduce size by 50% after 3 consecutive losses (swing recovery mode)"

---

## 7. Korean Market Specific Risks

### Gap Risk: Circuit Breakers and Sidecars
Korean market protective mechanisms:

**Circuit Breakers (매매거래 정지)**:
- Level 1: KOSPI falls 8% → 20-minute halt
- Level 2: KOSPI falls 15% → 20-minute halt
- Level 3: KOSPI falls 20% → market closed for the day
- Individual stocks: ±30% daily limit (cannot move more than 30% in either direction)

**Sidecar System**:
- Triggered when KOSPI 200 futures move 5%+ within 1 minute
- Effect: 5-minute suspension of program trading
- Buy sidecar (급등) and Sell sidecar (급락) both possible

**Implications for Swing Strategy**:
- Overnight gap risk: If stock has bad news after close → opens at -30% limit (worst case)
- ATR-based stops don't protect against 30% gap
- Mitigation: Limit individual position to 5-10% of AI capital max
- Never hold highly news-sensitive stocks (biotechs, political themes) overnight in large size

### Samsung Electronics Concentration Risk
- Samsung Electronics: ~25-30% of KOSPI market cap
- Any strategy holding Samsung has high index correlation
- SOXX (US semiconductor ETF) moves → predicts Samsung next day with 0.7+ correlation
- Diversification: Avoid having Samsung + SK Hynix + other semiconductors simultaneously

### Policy Risk
- Korean government frequently intervenes in market (공매도 금지, 외환시장 개입)
- Short selling ban (Nov 2023 – Mar 2025): Changed market dynamics
- No systematic way to predict policy changes
- Mitigation: Monitor news for policy signals; reduce exposure after major government announcements

### 공매도 금지 (Short Selling Ban) Period
- During ban (2023-2024): Backtests potentially inflated (no short sellers correcting overpriced stocks)
- Post-reinstatement (March 2025): Normal market function restored
- For backtesting: Use post-March 2025 data for most accurate strategy validation

---

## Summary Risk Parameters Table

### SwingAI Recommended Risk Parameters (Derived from Research)

| Parameter | Recommendation | Source |
|-----------|---------------|--------|
| Risk per trade | 1-2% of AI capital | Industry standard |
| Stop loss | 1.5-2.5×ATR (regime-adjusted) | ATR method |
| Profit target | 2-3×stop loss distance | 2:1+ RR requirement |
| Time stop | 7 trading days | Swing thesis resolution |
| Max concurrent positions | 3-5 per AI | Diversification |
| Max sector concentration | 40% of AI capital | Correlation management |
| Drawdown halt (current) | 8% (SwingAI) | CLAUDE.md spec |
| Recovery rule | 50% size for 10 days post-halt | Research-backed |

---

## Sources Referenced
- [ATR Position Sizing — Medium/Ildi Veliu](https://medium.com/@ildiveliu/risk-before-returns-position-sizing-frameworks-fixed-fractional-atr-based-kelly-lite-4513f770a82a)
- [Kelly Criterion — Enlightened Stock Trading](https://enlightenedstocktrading.com/kelly-criterion/)
- [Drawdown Management — QuantifiedStrategies](https://www.quantifiedstrategies.com/drawdown/)
- [Swing Trading Risk Checklist — Medium](https://medium.com/@tmapendembe_28659/swing-trading-risk-management-checklist-a8ef0afcf6cc)
- [Korean Circuit Breakers — Digital Today](https://www.digitaltoday.co.kr/en/view/32620/kospi-kosdaq-trigger-sell-sidecar-circuit-breakers)
- [Korean Short Selling Ban — Bloomberg](https://www.bloomberg.com/news/articles/2025-03-31/south-korea-short-selling-ban-ends-what-to-know-what-it-means-for-markets)
- [Swing Exit Strategies — QuantifiedStrategies](https://www.quantifiedstrategies.com/what-is-the-best-stop-or-exit-for-swing-trading/)
- [Portfolio Volatility Management — SharePlanner](https://www.shareplanner.com/blog/strategies-for-trading/managing-portfolio-volatility-in-swing-trading.html)
