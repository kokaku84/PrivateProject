import pandas as pd
from src.utils.logger import logger
from src.core.risk.institutional.v2.risk_utils import calc_risk_units

class OptimizerV2:
    """
    [Optimizer V2: Residual Risk Capacity Optimization]
    잔여 리스크 예산(Risk Budget) 및 섹터/포지션 한도 내에서만 지능적으로 재배분함.
    리스크 예산 준수를 최우선으로 함.
    """
    def __init__(self, config: dict):
        self.constraints = config.get("constraints", {})
        self.total_budget = config.get("risk_parameters", {}).get("total_risk_budget_units", 100)

    def process(self, df: pd.DataFrame, context: dict) -> pd.DataFrame:
        logger.info("[OptimizerV2] Running residual risk capacity optimization...")
        
        vol_map = context.get('vol_map', {})
        ledger = context.get('ledger')
        
        # 1. 현재 소모된 전체 리스크 계산 (Existing + Pipeline filtered New)
        existing_risk = sum(calc_risk_units(t, data['weight'], vol_map) for t, data in ledger.ledger.items()) if ledger else 0.0
        current_new_risk = sum(calc_risk_units(row['ticker'], row['raw_weight'], vol_map) for _, row in df.iterrows())
        total_risk = existing_risk + current_new_risk
        
        logger.info(f"[OptimizerV2] Initial Risk Check: {total_risk:.2f} (Existing: {existing_risk:.2f}, New: {current_new_risk:.2f})")
        
        # Neutered for 100k Micro-Capital test mode.
        # mood_risk_scale removed — DramaEngine mood must NOT affect capital sizing.
        # risk_budget_scale from DramaEvent is for narrative only.
        effective_budget = self.total_budget
        residual_risk = max(0.0, effective_budget - total_risk)

        # Disable optimization in Defensive/Emergency Modes
        risk_mode = context.get('risk_mode', 'NORMAL')
        if risk_mode != 'NORMAL':
            logger.info(f"[OptimizerV2] Custom Mode Locked ({risk_mode}). Optimization DISABLED.")
            return df

        if residual_risk <= 0.1: # 정밀도 향상을 위해 임계치 하향
            logger.info(f"[OptimizerV2] Minimal residual risk ({residual_risk:.2f}). Skipping optimization.")
            return df

        # 2. 재배분 시도 (점수 높은 종목 우선)
        logger.info(f"[OptimizerV2] Attempting to fill residual risk capacity: {residual_risk:.2f}")
        df = df.sort_values(by='final_score', ascending=False)
        
        max_sector = self.constraints.get("max_sector_cap_pct", 0.35)

        for idx, row in df.iterrows():
            if residual_risk <= 0.1: break

            ticker = row['ticker']
            sector = row['sector']
            vol = vol_map.get(ticker, 0.02)

            # 섹터 제약만 체크 (포지션 비중 한도 제거)
            existing_sector_exp = ledger.get_sector_exposure().get(sector, 0.0) if ledger else 0.0
            current_sector_total = existing_sector_exp + df[df['sector'] == sector]['raw_weight'].sum()
            can_add_by_sector = max(0.0, max_sector - current_sector_total)

            can_add_weight = can_add_by_sector
            
            if can_add_weight > 0:
                # 리스크 예산으로 보았을 때 추가 가능한 비중
                added_risk = can_add_weight * vol * 10000
                if added_risk > residual_risk:
                    added_weight = residual_risk / (vol * 10000 + 1e-9)
                    added_risk = residual_risk
                else:
                    added_weight = can_add_weight
                
                df.at[idx, 'raw_weight'] += added_weight
                residual_risk -= added_risk
                logger.debug(f"[OptimizerV2] Added {added_weight:.2%} to {ticker} (Risk: +{added_risk:.2f})")
                
        return df
