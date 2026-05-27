def calc_risk_units(ticker: str, weight: float, vol_map: dict, default_vol: float = 0.02) -> float:
    """Calculate risk units for a position: weight * volatility * 10000."""
    return weight * vol_map.get(ticker, default_vol) * 10000
