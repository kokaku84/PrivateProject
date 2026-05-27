import pandas as pd
import numpy as np
from src.utils.logger import logger

class VolatilityEngineV2:
    """
    [Precision Volatility Engine]
    ATR(Average True Range) 및 Rolling Standard Deviation을 사용하여 
    종목의 실시간/역사적 변동성을 정밀 산출함.
    """
    def __init__(self, config: dict):
        self.target_vol = config.get("target_volatility", 0.02)
        self.lookback = config.get("vol_lookback_days", 20)

    def calculate_vols(self, tickers: list, market_data: dict) -> dict:
        """
        종목 리스트에 대한 변동성 지표 산출.
        market_data: {ticker: pd.DataFrame(OHLCV)}
        """
        logger.info(f"[VolEngine] Calculating volatility for {len(tickers)} tickers...")
        vol_map = {}

        for ticker in tickers:
            data = market_data.get(ticker)
            if data is not None and not data.empty:
                # 1. Historical Volatility (Rolling StdDev of Log Returns)
                log_ret = np.log(data['close'] / data['close'].shift(1))
                hist_vol = log_ret.rolling(window=self.lookback).std().iloc[-1]
                
                # 2. ATR (Average True Range) Normalized by Price
                high_low = data['high'] - data['low']
                high_pc = (data['high'] - data['close'].shift(1)).abs()
                low_pc = (data['low'] - data['close'].shift(1)).abs()
                tr = pd.concat([high_low, high_pc, low_pc], axis=1).max(axis=1)
                atr = tr.rolling(window=self.lookback).mean().iloc[-1]
                atr_pct = atr / data['close'].iloc[-1] if data['close'].iloc[-1] != 0 else 0.02
                
                # 가중 결합 (예: HistVol 50% + ATR 50%)
                final_vol = (hist_vol if not np.isnan(hist_vol) else 0.02) * 0.5 + (atr_pct * 0.5)
                vol_map[ticker] = max(0.005, final_vol) # 최소 변동성 하한선 0.5%
            else:
                # 데이터 부재 시 기본값 제공
                vol_map[ticker] = self.target_vol
                
        return vol_map

    def get_regime(self, market_index_data: pd.DataFrame) -> str:
        """시장 지수 데이터를 분석하여 Regime(국면) 판단"""
        if market_index_data is None or market_index_data.empty:
            return "NORMAL"
            
        # 간단한 이평선 정배열/역배열 기반 국면 판정
        ma20 = market_index_data['close'].rolling(20).mean().iloc[-1]
        ma60 = market_index_data['close'].rolling(60).mean().iloc[-1]
        current = market_index_data['close'].iloc[-1]
        
        if current > ma20 > ma60: return "BULL"
        if current < ma20 < ma60: return "BEAR"
        return "SIDEWAYS"
