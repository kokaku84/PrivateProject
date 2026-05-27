import pandas as pd
from src.core.risk.institutional.v2.layers.base import BaseRiskLayer
from src.core.risk.institutional.v2.risk_utils import calc_risk_units
from src.utils.logger import logger


class PortfolioLayer(BaseRiskLayer):
    """
    [Layer 3: Portfolio Risk]
    - Risk budget scaling based on consumption
    - DRAMA_EMERGENCY: freeze new allocations, signal engine for proportional ledger scale-down
    - Defensive mode: proportional weight reduction per strategy
    """

    def __init__(self, config: dict):
        super().__init__(config)
        self.soft_limit = config.get("soft_limit_units", 100)
        self.hard_limit = config.get("hard_limit_units", 120)

    def process(self, df: pd.DataFrame, context: dict) -> pd.DataFrame:
        # Neutered for 100k Micro-Capital test mode.
        # No Margin Calls, no risk scaling, no DRAMA_EMERGENCY freezes.
        context["risk_mode"] = "NORMAL"
        return df
