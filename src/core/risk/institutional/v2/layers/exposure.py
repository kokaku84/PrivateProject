import pandas as pd
from src.core.risk.institutional.v2.layers.base import BaseRiskLayer

class ExposureLayer(BaseRiskLayer):
    """
    [Layer 2: Sector & Factor Exposure]
    - 섹터별 합산 노출도 Hard Cap (35%)
    - 테마별 클러스터 리스크 제어
    """
    def __init__(self, config: dict):
        super().__init__(config)
        self.max_sector = config.get("max_sector_cap_pct", 0.35)

    def process(self, df: pd.DataFrame, context: dict) -> pd.DataFrame:
        ledger = context.get('ledger')
        
        # 1. 섹터별 현재 노출도 파악 (장부 기반)
        existing_sector_exp = ledger.get_sector_exposure() if ledger else {}
        
        # 2. 신규 요청 비중 반영 시의 섹터 노출도 계산
        new_sector_groups = df.groupby('sector')['raw_weight'].sum()
        
        for sector, new_total in new_sector_groups.items():
            existing_total = existing_sector_exp.get(sector, 0.0)
            combined_total = existing_total + new_total
            
            if combined_total > self.max_sector:
                allowed_for_sector = max(0.0, self.max_sector - existing_total)
                scale = allowed_for_sector / (new_total + 1e-9)
                self.log_change(sector, "Layer2:Exposure", new_total, allowed_for_sector, f"Sector Cap ({self.max_sector:.0%}) hit with existing {existing_total:.2%}")
                
                # 해당 섹터 종목들 비례 축소
                df.loc[df['sector'] == sector, 'raw_weight'] *= scale
                
        return df
