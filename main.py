import atexit
import logging
import sys

# Guarantee log flush on any exit — prevents 0KB log files on Windows crashes.
atexit.register(logging.shutdown)

# Safe UTF-8 patch — must be FIRST, before any Korean text hits stdout.
# reconfigure() modifies the existing wrapper in-place — no double-wrap / no buffer close.
try:
    if sys.platform == "win32" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Initialize date-based output directory BEFORE importing logger.
# logger.py reads DailyOutputDir at import time to set the log file path.
from src.utils.output_dir import DailyOutputDir
DailyOutputDir.init()

from dotenv import load_dotenv
load_dotenv()

# Logger imported BEFORE engine — guarantees first log lands even if engine import crashes.
from src.utils.logger import logger
logger.info("================ SYSTEM BOOTING ================")
for _h in logger.handlers:
    try:
        _h.flush()
    except Exception:
        pass

from src.data.krx_name_cache import krx_name_cache
krx_name_cache.build()   # KRX 전체 종목명 로드 (~2700개) — 브리핑/스크립트 한글 종목명 출력용

from src.engine.live_trading_engine import LiveTradingEngine


def main():
    logger.info("STARTING AI HEDGE FUND REALITY SHOW")
    engine = LiveTradingEngine()
    engine.run_trading_day()


if __name__ == "__main__":
    main()
