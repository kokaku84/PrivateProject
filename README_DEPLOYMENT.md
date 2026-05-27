# New PC Deployment Guide

## Prerequisites
- Python 3.13+ (Windows 11 / WSL2 / macOS)
- uv (package manager): `pip install uv`

## Setup steps

1. **Clone repo**
   ```
   git clone <repo-url>
   cd new_py_trading_system
   ```

2. **Create virtual environment and install dependencies**
   ```
   uv venv
   uv pip install -r requirements.txt
   ```

3. **Configure environment**
   ```
   copy .env.example .env   # Windows
   cp .env.example .env      # Unix
   # Edit .env and fill in ANTHROPIC_API_KEY (and TELEGRAM_* if needed)
   ```

4. **Collect historical snapshot data** (required before backtesting)
   ```
   py scripts/collect_backtest_data.py --months 12
   ```
   This populates `data/snapshots/` from KRX / yfinance / Naver Finance.
   Runtime: ~60-90 minutes for 12 months.

5. **Verify data collection**
   ```
   py scripts/validate_data_integrity.py
   ```

6. **Run a single-month backtest**
   ```
   py _batch_backtest.py 2024-06-01 2024-06-30 --skip-weekends
   ```

7. **Live mode**
   Set `LIVE_MODE=1` in `.env`, then:
   ```
   py main_trading_engine.py
   ```

## Important files
- `CLAUDE.md` — project overview and 4-AI pipeline architecture
- `data/filter_log_*.md` — per-AI parameter decision history (BULL/BEAR/SIDEWAYS tuning)
- `data/regime_test_months.md` — canonical validation months per regime
- `.claude/rules/` — coding, security, testing rules for AI agents
- `plans/` — design documents and roadmaps

## Retrain ML models (optional)
```
py src/ml/train_lgbm.py
py src/ml/train_xgb.py
```
Trained `.pkl` files are written to `data/models/` (excluded from git — re-train on new PC).

## Notes
- `data/snapshots/_shared/` is committed (small shared universe data, re-used across dates)
- All snapshot subdirectories are empty on first clone — collect via scripts above
- `TEST_MODE=True` in `src/config/settings.py` limits capital to 400K KRW (4x100K); set False + CAPITAL_PER_AI=3_500_000 for production 14M KRW
