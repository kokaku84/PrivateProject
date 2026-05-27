import pandas as pd
from src.utils.logger import logger


class SizerV2:
    """
    [Sizer V2 — Cash Floor Division]

    FIX: Replaces volatility-normalized weights with direct integer share calculation.
    Formula: shares = available_cash // current_price  (Korean KRX integer shares rule)

    If price > available_cash → shares = 0 → trade is NATURALLY REJECTED.
    No minimum trade amount. No percentage caps. Pure affordability math.
    """

    def __init__(self, config: dict):
        # Legacy config keys retained for backward compat — not used in sizing math
        self.target_vol = config.get("target_volatility", 0.02)

    def process(self, df: pd.DataFrame, context: dict) -> pd.DataFrame:
        """
        Compute integer share quantities using cash floor division.

        context keys:
            prices      — {ticker: float}  current market prices
            cash_per_ai — float or {ai_name: float}  available cash per AI portfolio
                          Defaults to 100,000 KRW if not supplied.
        """
        logger.info("[SizerV2] Calculating share quantities (cash // price)...")

        prices  = context.get("prices", {})
        raw_cash = context.get("cash_per_ai", 100_000.0)
        cash    = float(raw_cash) if not isinstance(raw_cash, dict) else 100_000.0

        df = df.copy()

        def compute_shares(row: pd.Series) -> float:
            price = prices.get(row["ticker"], 0.0)
            if price <= 0 or cash <= 0:
                return 0.0
            return float(int(cash // price))

        df["shares"]     = df.apply(compute_shares, axis=1)
        df["raw_weight"] = df.apply(
            lambda r: (r["shares"] * prices.get(r["ticker"], 0.0)) / max(cash, 1.0),
            axis=1,
        )

        for _, row in df.iterrows():
            logger.debug(
                f"[SizerV2] {row['ticker']} | "
                f"Score: {row['final_score']:.1f} | "
                f"Shares: {row['shares']:.0f} | "
                f"Weight: {row['raw_weight']:.2%}"
            )

        return df
