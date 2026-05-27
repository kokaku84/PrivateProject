import re

# ==========================================
# 1. DATACLASSES (Strict Rules Applied)
# ==========================================
class Signal:
    def __init__(self, ticker: str, agent: str, score: float, confidence: float, reason: str, dialogue: str):
        if not re.match(r'^\d{6}$', ticker):
            raise ValueError(f"[SECURITY ALERT] US Ticker '{ticker}' detected! Only KRX 6-digit tickers allowed.")
        self.ticker = ticker
        self.agent = agent
        self.score = score
        self.confidence = confidence
        self.reason = reason
        self.dialogue = dialogue

class Order:
    def __init__(self, ticker: str, side: str, quantity: int, price: float, agent: str):
        self.ticker = ticker
        self.side = side
        self.quantity = quantity
        self.price = price
        self.agent = agent

# ==========================================
# 2. CORE ENGINES
# ==========================================
class PortfolioEngine:
    def __init__(self):
        # 1,000,000 KRW for each AI
        self.capital = {
            "EmotionalAI": 1000000.0,
            "StatisticalAI": 1000000.0,
            "SwingAI": 1000000.0
        }
        self.positions = {"EmotionalAI": {}, "StatisticalAI": {}, "SwingAI": {}}

    def deduct_funds(self, agent: str, amount: float):
        if self.capital[agent] >= amount:
            self.capital[agent] -= amount
            return True
        return False

    def add_position(self, agent: str, ticker: str, quantity: int):
        if ticker not in self.positions[agent]:
            self.positions[agent][ticker] = 0
        self.positions[agent][ticker] += quantity

class FakeBroker:
    def __init__(self, portfolio: PortfolioEngine):
        self.portfolio = portfolio

    def execute_order(self, order: Order):
        cost = order.quantity * order.price
        if order.side == "BUY":
            if self.portfolio.deduct_funds(order.agent, cost):
                self.portfolio.add_position(order.agent, order.ticker, order.quantity)
                print(f"[FakeBroker] EXECUTION FILLED: {order.agent} BOUGHT {order.quantity} shares of {order.ticker} at {cost:,.0f} KRW.")
                print(f"   -> {order.agent} Remaining Cash: {self.portfolio.capital[order.agent]:,.0f} KRW")
                return True
            else:
                print(f"[FakeBroker] REJECTED: Insufficient funds for {order.agent}.")
                return False

# ==========================================
# 3. MAIN PIPELINE EXECUTION
# ==========================================
def main():
    print("STARTING LIVE PRODUCTION ENGINE (KRX ONLY)")
    portfolio = PortfolioEngine()
    broker = FakeBroker(portfolio)

    # 1. AI Generates Signals (Only 6-digit KRX allowed)
    try:
        signals = [
            Signal("005930", "EmotionalAI", 85.0, 0.8, "Semiconductor hype mapped to KR", "News flow is great. Must get in now!"),
            Signal("000660", "StatisticalAI", 72.0, 0.7, "Volatility mean reversion", "Model probability 72%. Positive expected value. Entering.")
        ]
    except ValueError as e:
        print(e)
        return

    # 2. Execution Phase
    print("\n--- EXECUTION PHASE ---")
    for sig in signals:
        print(f"\n[DramaNarrator] {sig.agent}: \"{sig.dialogue}\"")

        # Mocking an order logic: Buy 10 shares at 75,000 KRW
        market_price = 75000.0
        qty = 10
        order = Order(ticker=sig.ticker, side="BUY", quantity=qty, price=market_price, agent=sig.agent)

        broker.execute_order(order)

if __name__ == "__main__":
    main()
