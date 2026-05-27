import logging
import sys
from datetime import datetime
from src.config import settings
from src.utils.output_dir import DailyOutputDir

# ── Singleton guards ────────────────────────────────────────────────────────
# Tracks which logger names have had handlers attached.  Checked before any
# handler is added so that repeated calls from parallel threads (e.g., the
# 8-worker KoreaMarketScanner pool) never create duplicate handlers or new
# log files.  Plain set operations are protected by Python's GIL.
_initialized_loggers: set = set()

# Ensure the Windows UTF-8 stdout patch only fires once regardless of how
# many modules import this file.
_stdout_patched: bool = False


def setup_logger(name: str):
    """
    Return a named logger, adding handlers EXACTLY ONCE per logger name.

    Thread-safe: the GIL protects the set membership check, so even when
    multiple scanner worker threads call this simultaneously the first caller
    wins and all others receive the already-configured object.
    """
    logger = logging.getLogger(name)

    # Fast-path: already initialised — return immediately
    if name in _initialized_loggers:
        return logger

    # --- first-time setup for this name ----------------------------------
    logger.setLevel(settings.LOG_LEVEL)

    formatter = logging.Formatter(
        '[%(asctime)s.%(msecs)03d] [%(name)s] [%(levelname)s] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # Patch stdout for UTF-8 / Korean support on Windows — once globally.
    # reconfigure() modifies the existing wrapper in-place; avoids the
    # double-wrap / closed-buffer crash when main.py patches first.
    global _stdout_patched
    if sys.platform == 'win32' and not _stdout_patched:
        if hasattr(sys.stdout, 'reconfigure'):
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        elif hasattr(sys.stdout, 'buffer'):
            import io
            sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
        _stdout_patched = True

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    # Mark as initialised BEFORE adding handlers so a racing thread that
    # passes the set-check above will see the flag and return early.
    _initialized_loggers.add(name)

    logger.addHandler(console_handler)

    return logger


# Module-level singleton — every `from src.utils.logger import logger` shares this
logger = setup_logger("TradingEngine")
