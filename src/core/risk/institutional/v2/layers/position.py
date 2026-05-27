import pandas as pd
from src.core.risk.institutional.v2.layers.base import BaseRiskLayer

class PositionLayer(BaseRiskLayer):
    """
    [Layer 1: Position Constraints]
    - 세션별 Add-on 제약 (비중 한도 없음)
    """
    def __init__(self, config: dict):
        super().__init__(config)

    def process(self, df: pd.DataFrame, context: dict) -> pd.DataFrame:
        return df
