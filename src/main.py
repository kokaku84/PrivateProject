"""
AI Hedge Fund Reality Show — entry point.

Three AI traders (EmotionalAI, StatisticalAI, SwingAI) compete independently
with their own capital, risk engines, and personalities.

Routes to LiveTradingEngine (8-module pipeline). Scheduler.py has been removed.
"""

# ── MUST be first — load .env before any src imports touch os.getenv() ──────
import os
from pathlib import Path
from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parent.parent   # py_trading_system/
load_dotenv(_PROJECT_ROOT / ".env", override=True)
print(f"[*] GLOBAL ENV CHECK: GROQ_KEY_FOUND={bool(os.getenv('GROQ_API_KEY'))}")
# ─────────────────────────────────────────────────────────────────────────────

from src.utils.logger import logger
from src.engine.live_trading_engine import LiveTradingEngine


def run_simulation():
    """AI Hedge Fund Reality Show main loop."""
    logger.info("Initializing AI Hedge Fund Reality Show...")

    engine = LiveTradingEngine()

    try:
        engine.run_trading_day()
        logger.info("Trading day complete.")
    except KeyboardInterrupt:
        logger.warning("Simulation interrupted by user.")
    except Exception as e:
        logger.critical(f"FATAL ERROR in main loop: {e}", exc_info=True)


if __name__ == "__main__":
    run_simulation()
    logger.info("Simulation completed successfully.")
