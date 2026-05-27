import pandas as pd
from src.utils.logger import logger

class ExposureLedger:
    """
    [Unified Exposure Ledger]
    오전(Morning)과 오후(Afternoon) 세션의 포지션을 통합 관리하는 장부 시스템.
    세션 간 리스크 노출도의 연속성을 보장함.
    """
    def __init__(self):
        # schema: {ticker: {'weight': float, 'last_session': str, 'sector': str}}
        self.ledger = {}

    def update(self, session: str, df: pd.DataFrame):
        """
        세션 실행 결과로 장부를 업데이트함.
        """
        logger.info(f"[Ledger] Updating ledger for session: {session}")
        
        # 이전 세션 기록은 유지하되, 현재 세션 결과로 덮어쓰거나 추가함
        # 실전에서는 '보유량' 개념으로 관리되어야 함
        for _, row in df.iterrows():
            ticker = row['ticker']
            self.ledger[ticker] = {
                'weight': row['raw_weight'],
                'session': session,
                'sector': row.get('sector', 'UNKNOWN')
            }
            
    def get_total_exposure(self) -> float:
        """현재 장부상의 총 노출 비중 합계"""
        return sum(item['weight'] for item in self.ledger.values())

    def get_sector_exposure(self) -> dict:
        """섹터별 합산 노출도 반환"""
        sector_map = {}
        for item in self.ledger.values():
            s = item['sector']
            sector_map[s] = sector_map.get(s, 0.0) + item['weight']
        return sector_map

    def get_ticker_weight(self, ticker: str) -> float:
        """특정 종목의 현재 노출 비중"""
        return self.ledger.get(ticker, {}).get('weight', 0.0)

    def clear(self):
        """장부 초기화 (신규 거래일 시작 시)"""
        self.ledger = {}
        logger.info("[Ledger] Exposure ledger cleared for new trading day.")
