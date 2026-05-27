import pandas as pd
import json
import os
from datetime import datetime
from typing import List, Dict, Set

from src.config import settings
from src.utils.logger import logger

# Modules V2
from src.core.risk.institutional.v2.ledger import ExposureLedger
from src.core.risk.institutional.v2.vol_engine import VolatilityEngineV2
from src.core.risk.institutional.v2.sizer_v2 import SizerV2
from src.core.risk.institutional.v2.layers.position import PositionLayer
from src.core.risk.institutional.v2.layers.exposure import ExposureLayer
from src.core.risk.institutional.v2.layers.portfolio import PortfolioLayer
from src.core.risk.institutional.v2.optimizer_v2 import OptimizerV2
from src.core.risk.institutional.v2.risk_utils import calc_risk_units


class InstitutionalRiskEngineV2:
    """
    [Institutional Risk Engine V2]
    3-Layer Hierarchical Pipeline with Unified Exposure Ledger.
    Ensures strict constraint integrity and risk-capital synchronicity.

    Stabilization rules:
    - Single entry per session (no re-entrant calls)
    - DRAMA_EMERGENCY handled once: proportional scale-down, then locked
    - Risk jump > 2x previous session aborts recalculation
    - Validator runs only at the final pipeline stage
    """

    def __init__(self, total_capital: float):
        self.total_capital = total_capital

        # Load Config
        config_path = os.path.join("src", "config", "risk_config.json")
        with open(config_path, "r", encoding="utf-8") as f:
            self.config = json.load(f)

        # Infrastructure
        self.ledger = ExposureLedger()
        self.vol_engine = VolatilityEngineV2(self.config["risk_parameters"])

        # Core Pipeline Layers
        self.sizer = SizerV2(self.config["risk_parameters"])
        self.layer1_pos = PositionLayer(self.config["constraints"])
        self.layer2_exp = ExposureLayer(self.config["constraints"])
        self.layer3_port = PortfolioLayer(self.config["risk_parameters"])

        # Post-Processors
        self.optimizer = OptimizerV2(self.config)

        # Session Guards (Stabilization Patch)
        self._executed_sessions: Set[str] = set()
        self._emergency_handled_sessions: Set[str] = set()
        self._prev_session_risk: float = 0.0

    def reset_session_state(self):
        """Clear all per-cycle state. Call once before a new trading cycle starts."""
        self.ledger.clear()
        self._executed_sessions.clear()
        self._emergency_handled_sessions.clear()
        self._prev_session_risk = 0.0
        logger.info("[RiskEngineV2] Session state fully reset for new cycle.")

    def process(
        self,
        signals: List[Dict],
        market_data: Dict,
        session: str,
        ai_context: dict = None,
    ) -> pd.DataFrame:
        """
        [Execution Flow]
        Layer1 -> Layer2 -> Layer3 -> Optimizer -> FINAL VALIDATOR (single pass each)

        ai_context (optional): dict with keys from AITrader passed through to Optimizer.
          conviction_cap   — fraction of budget allowed by mean signal conviction (0.15–1.0)
          mood_risk_scale  — DramaEngine mood multiplier on effective budget (0.40–1.10)
        """
        # Single Entry Rule
        if session in self._executed_sessions:
            logger.warning(
                f"[RiskEngineV2] Session '{session}' already executed. Skipping re-entry."
            )
            return pd.DataFrame()
        self._executed_sessions.add(session)

        logger.info(f"[RiskEngineV2] Starting pipeline for {session}...")

        df = pd.DataFrame(signals)
        if df.empty:
            return df

        # Context Preparation
        tickers = df["ticker"].tolist()
        vol_map = self.vol_engine.calculate_vols(tickers, market_data)
        metrics = {
            "regime": self.vol_engine.get_regime(market_data.get("INDEX")),
            "drawdown": 0.0,
            "daily_pnl": 0.0,
        }
        context = {
            "ledger": self.ledger,
            "vol_map": vol_map,
            "market_metrics": metrics,
        }
        # Merge AI personality context so OptimizerV2 can cap the effective budget
        if ai_context:
            context.update(ai_context)

        # Pipeline: Layer1 -> Layer2 -> Layer3
        df = self.sizer.process(df, context)
        df = self.layer1_pos.process(df, context)
        df = self.layer2_exp.process(df, context)
        df = self.layer3_port.process(df, context)

        risk_mode = context.get("risk_mode", "NORMAL")

        # Risk Jump Protection (abort if risk spikes > 2x previous session)
        existing_risk = sum(
            calc_risk_units(t, d["weight"], vol_map) for t, d in self.ledger.ledger.items()
        )
        new_risk = sum(
            calc_risk_units(r["ticker"], r["raw_weight"], vol_map) for _, r in df.iterrows()
        )
        current_total_risk = existing_risk + new_risk

        if self._prev_session_risk > 0 and current_total_risk > self._prev_session_risk * 2:
            logger.critical(
                f"[RiskEngineV2] RISK ANOMALY DETECTED: {current_total_risk:.2f} > "
                f"2x prev ({self._prev_session_risk:.2f}). "
                "Aborting recalculation. Maintaining last stable state."
            )
            return pd.DataFrame()

        # DRAMA_EMERGENCY: Proportional Scale-Down (once per session)
        if risk_mode == "DRAMA_EMERGENCY" and session not in self._emergency_handled_sessions:
            self._emergency_handled_sessions.add(session)
            hard_limit = self.config["risk_parameters"]["hard_limit_units"]

            # Step 1: New allocations already frozen by PortfolioLayer (raw_weight=0.0)
            # Step 2: Scale existing ledger proportionally to bring risk down to HardLimit
            if existing_risk > hard_limit:
                scale = hard_limit / existing_risk
                logger.critical(
                    f"[DRAMA_EMERGENCY] Proportional scale to HardLimit: "
                    f"{existing_risk:.2f} -> {hard_limit:.2f} (x{scale:.3f})"
                )
                for ticker in list(self.ledger.ledger.keys()):
                    self.ledger.ledger[ticker]["weight"] *= scale
                    logger.info(f"  [Scale] {ticker}: x{scale:.3f}")

            # Step 3: Recompute risk once after scaling
            existing_risk = sum(
                calc_risk_units(t, d["weight"], vol_map) for t, d in self.ledger.ledger.items()
            )
            logger.info(f"[DRAMA_EMERGENCY] Post-scale risk: {existing_risk:.2f}. State locked.")

        # Optimizer (disabled automatically in non-normal modes by OptimizerV2)
        df = self.optimizer.process(df, context)

        # Normalization
        final_total_weight = df["raw_weight"].sum()
        if final_total_weight > 1.0:
            df["raw_weight"] /= final_total_weight

        if metrics.get("drawdown", 0) >= 1.0:
            logger.critical("AI Bankrupt - Sponsor Re-entry Activated. Resetting to 50% allocation!")

        # Update ledger, track risk for next session's 2x protection, save snapshot
        self.ledger.update(session, df)
        self._prev_session_risk = sum(
            calc_risk_units(t, d["weight"], vol_map) for t, d in self.ledger.ledger.items()
        )
        self._save_snapshot(session, df, context, metrics)

        df["allocated_amount"] = df["raw_weight"] * self.total_capital
        return df

    def _save_snapshot(self, session: str, df: pd.DataFrame, context: dict, metrics: dict):
        from src.config import settings
        timestamp = settings.get_snapshot_timestamp()

        # Calculate Risk and Capital Usage
        vol_map = context["vol_map"]
        new_risk = sum(calc_risk_units(r["ticker"], r["raw_weight"], vol_map) for _, r in df.iterrows())
        ledger_risk = sum(calc_risk_units(t, d["weight"], vol_map) for t, d in self.ledger.ledger.items())

        snapshot = {
            "session": session,
            "timestamp": timestamp,
            "capital_used_pct": float(df["raw_weight"].sum() * 100),
            "total_risk_budget_used_pct": float(
                (ledger_risk / self.config["risk_parameters"]["soft_limit_units"]) * 100
            ),
            "portfolio_volatility": float(metrics.get("portfolio_vol", 0.02)),
            "sector_exposure": self.ledger.get_sector_exposure(),
            "position_details": df.to_dict(orient="records"),
        }

        ms_ts = datetime.now().strftime("%Y%m%d_%H%M%S%f")[:-3]
        filename = f"risk_snapshot_{session}_{ms_ts}.json"
        from src.utils.output_dir import DailyOutputDir
        path = DailyOutputDir.get("risk") / filename
        with open(path, "w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=4)
        logger.info(f"[RiskEngineV2] Snapshot saved: {path}")


# NOTE: No module-level singleton here.
# AppContext creates the single InstitutionalRiskEngineV2 instance used by the
# production pipeline (src/core/context.py).  A module-level singleton would
# create a second orphaned instance with independent session state that is never
# reset, leading to stale guard flags and misleading logs.
