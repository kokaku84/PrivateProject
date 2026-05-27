import pandas as pd
from abc import ABC, abstractmethod
from src.utils.logger import logger

class BaseRiskLayer(ABC):
    """
    [Base Risk Layer]
    모든 리스크 계층의 추상 기본 클래스. 
    계층적 무결성(Hierarchical Integrity)을 보장하기 위해 표준화된 인터페이스 제공.
    """
    def __init__(self, config: dict):
        self.config = config

    @abstractmethod
    def process(self, df: pd.DataFrame, context: dict) -> pd.DataFrame:
        """
        리스크 제약 적용. 
        df: 현재 후보 종목 및 비중
        context: {ledger, market_metrics, vol_map, ...}
        """
        pass

    def log_change(self, ticker: str, layer_name: str, before: float, after: float, reason: str):
        if abs(before - after) > 1e-6:
            logger.info(f"[{layer_name}] {ticker} | {before:.2%} -> {after:.2%} | {reason}")
