# HunterAI RR Improvement Research — 2026-05-27

**Query:** Techniques to convert high-WR (82%) low-RR (1.24) Korean stock intraday volume breakout strategy to RR >= 2.0

**Source:** Gemini CLI (1 call)

**Context:**
- Strategy: EOD hold until 15:20 KST, entry on vol>=3x + price>=+5%
- Current: n=62, WR=82.3%, RR=1.24, PF=5.72
- Constraints: No multi-day hold, no ATR SL/TP (rejected), no high-proximity filters (too restrictive)

---

## Topic 1: Intraday Exit Laddering (The 40/40/20 Model)

To hit RR 2.0, transition from "hold until EOD" to "volatility-adjusted laddering":

- **TP1 (40% of position):** Exit at 1.0 RR (~+3-4% from entry). Immediately move SL to breakeven + 0.3% (to cover tax/fees).
- **TP2 (40% of position):** Exit at 1st Volatility Interruption (VI) level. In Korea, VI is usually +10% from the open. Since entry is at >=5%, VI provides a natural target around 1.5–2.0 RR.
- **TP3 (20% "Runner"):** Hold until 15:10 KST or a 1-min 20MA reversal.
- **Time-Decay Exit:** If TP1 not reached within 20 minutes, exit 50% at market. KOSDAQ breakout momentum decays rapidly if not sustained by secondary volume waves (SNU, 2021).

## Topic 2: 매집봉 & 정배열 Confluence

- **정배열 requirement:** Breakout inside aligned MA structure (5 > 20 > 60 > 120) increases RR
- **매집봉 cross:** Entry most potent when price crosses the HIGH of the preceding 매집봉 candle (within 5 days: abnormal volume + long upper shadow)
- **KOSDAQ vs KOSPI size:** For RR 2.0, prioritize KOSDAQ stocks with market cap 100B–500B KRW. Large-caps (KOSPI 200) rarely provide intraday range for RR 2.0 without multi-day momentum.

## Topic 3: Position Sizing (Tax-Adjusted Kelly)

- **Fractional Kelly (1/4):** Use 25% Kelly size
- **Tax friction adjustment:** Subtract 0.25% (Korean sell-side tax + slippage) from average win, add to average loss. This "friction-adjusted edge" prevents over-sizing in low-volatility regimes where tax erodes RR.
- Conditional sizing: larger size in BULL regime + A-grade setup quality implied

## Topic 4: Academic Context (J-Shape Returns)

- Lai et al. (2022) on KOSPI confirms "J-shape" intraday return curve: momentum highest at 09:00–09:30 and 15:00–15:30
- **Market Intraday Momentum (MIM):** If first 30-min volume is top 40% of 20-day average, probability of "strong finish" (EOD surge) increases ~62%. Justifies holding the 20% Runner until 15:20.
- SNU 2021: KOSDAQ breakout momentum decays if not sustained by secondary volume waves within 20 minutes.

## Topic 5: Multi-Position Management

- **Theme limit:** Never hold more than 2 positions in the same 테마주 sector (e.g., secondary batteries)
- **Correlation cap:** Max 3 total simultaneous positions
- **Rationale:** Korean retail market KOSDAQ drops (투매) trigger correlated liquidations across all breakout stocks regardless of individual setup quality.

---

**Gemini CLI calls:** 1 (after 2 failed attempts due to shell quoting issues with special characters)
