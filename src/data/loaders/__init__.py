import pandas as pd
from typing import List
from src.data.loaders.krx_loader import DataLoader

# Singleton instance for backward compatibility or shared use
data_loader = DataLoader()

# Future: USMarketLoader, CryptoLoader etc. can be added here
