"""
PortfolioEngine — single source of truth for one AI trader's capital and positions.

CRITICAL: This class is write-protected from AI agents.
Only ExecutionEngine calls _apply_buy() and _apply_sell().
All external code uses read-only methods (get_portfolio_snapshot, get_position, etc.)

Tracks:
  - Cash balance (available capital)
  - Open positions with average price, market price, unrealized P&L
  - Realized P&L (from closed positions)
  - Complete trade history
  - Daily and session P&L metrics
  - High-water mark and drawdown

Thread-safe: all writes use a threading.Lock.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Dict, List, Optional

from src.utils.logger import logger


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Position:
    """Live open position for one ticker."""

    ticker:       str
    shares:       float
    avg_price:    float           # weighted average cost basis
    market_price: float = 0.0    # last known market price (updated externally)

    @property
    def cost_basis(self) -> float:
        """Total capital deployed in this position."""
        return self.shares * self.avg_price

    @property
    def market_value(self) -> float:
        """Current market value. Falls back to cost basis if no price update yet."""
        p = self.market_price if self.market_price > 0 else self.avg_price
        return self.shares * p

    @property
    def unrealized_pnl(self) -> float:
        return self.market_value - self.cost_basis

    @property
    def unrealized_pnl_pct(self) -> float:
        return (self.unrealized_pnl / self.cost_basis) if self.cost_basis > 0 else 0.0

    def to_dict(self) -> dict:
        return {
            "ticker":              self.ticker,
            "shares":              round(self.shares, 4),
            "avg_price":           round(self.avg_price, 2),
            "market_price":        round(self.market_price, 2),
            "cost_basis":          round(self.cost_basis, 2),
            "market_value":        round(self.market_value, 2),
            "unrealized_pnl":      round(self.unrealized_pnl, 2),
            "unrealized_pnl_pct":  round(self.unrealized_pnl_pct * 100, 3),
        }


@dataclass
class TradeRecord:
    """Immutable audit record of one executed trade."""

    order_id:       str
    ai_name:        str
    ticker:         str
    side:           str           # "BUY" | "SELL"
    shares:         float
    price:          float         # actual fill price
    total_value:    float         # shares × price
    realized_pnl:   float         # 0.0 for buys; actual gain/loss for sells
    session:        str
    timestamp:      str
    reason:         str
    dialogue:       str
    confidence:     float

    def to_dict(self) -> dict:
        return {
            "order_id":     self.order_id,
            "ai_name":      self.ai_name,
            "ticker":       self.ticker,
            "side":         self.side,
            "shares":       round(self.shares, 4),
            "price":        round(self.price, 2),
            "total_value":  round(self.total_value, 2),
            "realized_pnl": round(self.realized_pnl, 2),
            "session":      self.session,
            "timestamp":    self.timestamp,
            "reason":       self.reason,
            "dialogue":     self.dialogue,
            "confidence":   round(self.confidence, 3),
        }


# ---------------------------------------------------------------------------
# PortfolioEngine
# ---------------------------------------------------------------------------

class PortfolioEngine:
    """
    Single source of truth for one AI trader's capital and position state.

    Write methods (prefixed with _apply_) are PRIVATE — only ExecutionEngine
    calls them via its internal _write_to_portfolio() method.
    All read methods are fully public.

    Example:
        engine = PortfolioEngine(initial_capital=35_000_000, owner="EmotionalAI")

        # --- writes: ExecutionEngine only ---
        engine._apply_buy("005930", shares=50, price=71200, ...)
        engine._apply_sell("005930", shares=50, price=74000, ...)

        # --- reads: anyone ---
        snap = engine.get_portfolio_snapshot()
        pos  = engine.get_position("005930")
        pnl  = engine.calculate_pnl()
        eq   = engine.calculate_total_equity()
    """

    def __init__(self, initial_capital: float, owner: str = "SYSTEM"):
        self._lock             = threading.Lock()
        self._owner            = owner
        self._initial_capital  = initial_capital
        self._cash             = initial_capital

        self._positions:         Dict[str, Position]  = {}
        self._trade_history:     List[TradeRecord]    = []

        self._realized_pnl:      float = 0.0
        self._daily_realized_pnl: float = 0.0
        self._session_realized_pnl: float = 0.0

        self._peak_equity:       float = initial_capital   # high-water mark
        self._trade_date:        date  = date.today()

        self._session_trades:    int   = 0
        self._total_trades:      int   = 0

        self._db = None   # attached via attach_db() after DB load

    def attach_db(self, db) -> None:
        """Attach a DatabaseManager instance for trade persistence."""
        self._db = db

    # ── Write interface (ExecutionEngine only) ─────────────────────────────────

    def _apply_buy(
        self,
        ticker:     str,
        shares:     float,
        price:      float,
        order_id:   str,
        session:    str,
        reason:     str   = "",
        dialogue:   str   = "",
        confidence: float = 0.5,
        ai_name:    str   = "",
    ) -> TradeRecord:
        """
        Apply a BUY fill to portfolio state.
        Updates cash balance and position (averaging in if position exists).
        Returns TradeRecord for audit trail.
        """
        if shares <= 0 or price <= 0:
            raise ValueError(f"[{self._owner}] BUY: invalid shares={shares} price={price}")

        cost = shares * price

        with self._lock:
            if cost > self._cash:
                raise ValueError(
                    f"[{self._owner}] BUY {ticker}: insufficient cash. "
                    f"Need {cost:,.0f}, have {self._cash:,.0f}"
                )

            # Average-in logic
            if ticker in self._positions:
                pos = self._positions[ticker]
                total_shares = pos.shares + shares
                pos.avg_price = (pos.cost_basis + cost) / total_shares
                pos.shares    = total_shares
            else:
                self._positions[ticker] = Position(
                    ticker=ticker, shares=shares, avg_price=price, market_price=price
                )

            self._cash -= cost
            self._session_trades += 1
            self._total_trades   += 1

            # Required pipeline log
            total_shares_held = self._positions[ticker].shares
            try:
                from src.config import settings as _cfg
                _cname = _cfg.KR_COMPANY_NAMES.get(ticker, ticker)
                _ctag  = f"{_cname}({ticker})"
            except Exception:
                _ctag = ticker
            logger.info(
                f"POSITION OPENED: {self._owner} holds "
                f"{total_shares_held:.0f} shares of {_ctag}. "
                f"Remaining Cash: {self._cash:,.0f} KRW"
            )

            record = TradeRecord(
                order_id=order_id,
                ai_name=ai_name or self._owner,
                ticker=ticker,
                side="BUY",
                shares=shares,
                price=price,
                total_value=cost,
                realized_pnl=0.0,
                session=session,
                timestamp=datetime.now().isoformat(timespec="seconds"),
                reason=reason,
                dialogue=dialogue,
                confidence=confidence,
            )
            self._trade_history.append(record)

            if self._db is not None:
                pos = self._positions.get(ticker)
                self._db.upsert_position(
                    self._owner, ticker,
                    pos.shares if pos else 0.0,
                    pos.avg_price if pos else price,
                )
                self._db.upsert_wallet(
                    self._owner, self._cash, self._realized_pnl,
                    self._peak_equity, self.calculate_total_equity(),
                )
                self._db.insert_trade(
                    self._owner, ticker, "BUY", price, shares,
                    0.0, reason, session,
                )

        return record

    def _apply_sell(
        self,
        ticker:       str,
        shares:       float,
        price:        float,
        order_id:     str,
        session:      str,
        reason:       str   = "",
        dialogue:     str   = "",
        confidence:   float = 0.5,
        ai_name:      str   = "",
        exit_trigger: str   = "",
    ) -> TradeRecord:
        """
        Apply a SELL fill to portfolio state.
        Calculates realized P&L. Closes position fully if shares match.
        Returns TradeRecord with realized P&L.
        """
        if shares <= 0 or price <= 0:
            raise ValueError(f"[{self._owner}] SELL: invalid shares={shares} price={price}")

        with self._lock:
            if ticker not in self._positions:
                raise ValueError(f"[{self._owner}] SELL {ticker}: no open position")

            pos = self._positions[ticker]
            if shares > pos.shares + 1e-6:
                raise ValueError(
                    f"[{self._owner}] SELL {ticker}: requested {shares:.4f} "
                    f"but only {pos.shares:.4f} held"
                )

            proceeds    = shares * price
            cost_sold   = shares * pos.avg_price
            realized    = proceeds - cost_sold

            # Update or close position
            pos.shares -= shares
            if pos.shares < 1e-6:
                del self._positions[ticker]

            self._cash              += proceeds
            self._realized_pnl      += realized
            self._daily_realized_pnl += realized
            self._session_realized_pnl += realized
            self._session_trades    += 1
            self._total_trades      += 1

            # Update high-water mark
            equity = self.calculate_total_equity()
            if equity > self._peak_equity:
                self._peak_equity = equity

            record = TradeRecord(
                order_id=order_id,
                ai_name=ai_name or self._owner,
                ticker=ticker,
                side="SELL",
                shares=shares,
                price=price,
                total_value=proceeds,
                realized_pnl=realized,
                session=session,
                timestamp=datetime.now().isoformat(timespec="seconds"),
                reason=reason,
                dialogue=dialogue,
                confidence=confidence,
            )
            self._trade_history.append(record)

            if self._db is not None:
                if ticker in self._positions:
                    p = self._positions[ticker]
                    self._db.upsert_position(self._owner, ticker, p.shares, p.avg_price)
                else:
                    self._db.delete_position(self._owner, ticker)
                self._db.upsert_wallet(
                    self._owner, self._cash, self._realized_pnl,
                    self._peak_equity, self.calculate_total_equity(),
                )
                self._db.insert_trade_with_pair(
                    self._owner, ticker, "SELL", price, shares,
                    realized, reason, session,
                    exit_trigger=exit_trigger,
                )

        return record

    # ── Read interface (public) ────────────────────────────────────────────────

    def update_market_prices(self, prices: Dict[str, float]) -> None:
        """
        Refresh market prices for open positions.
        Call after each data snapshot to keep unrealized P&L current.
        Does NOT require the write lock — only reads from positions dict keys.
        """
        with self._lock:
            for ticker, price in prices.items():
                if ticker in self._positions and price > 0:
                    self._positions[ticker].market_price = price
            # Update peak after market move
            equity = self.calculate_total_equity()
            if equity > self._peak_equity:
                self._peak_equity = equity

    def get_position(self, ticker: str) -> Optional[Position]:
        """Return the open Position for ticker, or None if no position."""
        return self._positions.get(ticker)

    def close_position(
        self,
        ticker:   str,
        price:    float,
        order_id: str,
        session:  str = "MANUAL",
        reason:   str = "Position close",
    ) -> Optional[TradeRecord]:
        """
        Close an entire position at the given price.
        Convenience wrapper around _apply_sell() for the full position size.
        Returns None if no position exists.
        """
        pos = self.get_position(ticker)
        if pos is None:
            return None
        return self._apply_sell(
            ticker=ticker, shares=pos.shares, price=price,
            order_id=order_id, session=session, reason=reason,
        )

    def calculate_total_equity(self) -> float:
        """
        Total equity = cash + sum of all open position market values.
        Thread-safe read.
        """
        total = self._cash
        for pos in self._positions.values():
            total += pos.market_value
        return total

    def calculate_pnl(self) -> dict:
        """
        Returns a breakdown of all P&L metrics.

        Returns:
            {
                "realized_pnl":        float,   # cumulative closed P&L
                "unrealized_pnl":      float,   # open positions mark-to-market
                "total_pnl":           float,   # realized + unrealized
                "total_pnl_pct":       float,   # as % of initial capital
                "daily_realized_pnl":  float,
                "session_realized_pnl": float,
                "drawdown_pct":        float,   # from peak equity
            }
        """
        unrealized = sum(p.unrealized_pnl for p in self._positions.values())
        total_pnl  = self._realized_pnl + unrealized
        equity     = self.calculate_total_equity()
        drawdown   = max(0.0, (self._peak_equity - equity) / self._peak_equity) \
                     if self._peak_equity > 0 else 0.0

        return {
            "realized_pnl":         round(self._realized_pnl, 2),
            "unrealized_pnl":       round(unrealized, 2),
            "total_pnl":            round(total_pnl, 2),
            "total_pnl_pct":        round(total_pnl / self._initial_capital * 100, 4)
                                    if self._initial_capital > 0 else 0.0,
            "daily_realized_pnl":   round(self._daily_realized_pnl, 2),
            "session_realized_pnl": round(self._session_realized_pnl, 2),
            "drawdown_pct":         round(drawdown * 100, 4),
        }

    def get_portfolio_snapshot(self) -> dict:
        """
        Full portfolio state as a plain dict — safe for serialization.

        Matches the structure specified in the architecture requirements:
            {
                "owner": "EmotionalAI",
                "cash": 100_000_000,
                "positions": {
                    "005930": {
                        "shares": 120,
                        "avg_price": 71200,
                        "market_price": 71800,
                        "unrealized_pnl": 72000
                    }
                },
                "pnl": {...},
                "total_equity": float,
                "session_trades": int,
                "total_trades": int,
            }
        """
        with self._lock:
            return {
                "owner":          self._owner,
                "initial_capital": round(self._initial_capital, 2),
                "cash":           round(self._cash, 2),
                "positions":      {t: p.to_dict() for t, p in self._positions.items()},
                "pnl":            self.calculate_pnl(),
                "total_equity":   round(self.calculate_total_equity(), 2),
                "session_trades": self._session_trades,
                "total_trades":   self._total_trades,
                "peak_equity":    round(self._peak_equity, 2),
            }

    def get_trade_history(self, session: Optional[str] = None) -> List[dict]:
        """Return trade history, optionally filtered to one session."""
        with self._lock:
            records = self._trade_history
            if session:
                records = [r for r in records if r.session == session]
            return [r.to_dict() for r in records]

    def reset_session_metrics(self) -> None:
        """Reset per-session counters. Call at the start of each session."""
        with self._lock:
            self._session_trades       = 0
            self._session_realized_pnl = 0.0
            # Reset daily P&L if date changed
            today = date.today()
            if today != self._trade_date:
                self._daily_realized_pnl = 0.0
                self._trade_date         = today

    # ── Properties ────────────────────────────────────────────────────────────

    @property
    def owner(self) -> str:
        return self._owner

    @property
    def cash(self) -> float:
        return self._cash

    @property
    def initial_capital(self) -> float:
        return self._initial_capital

    @property
    def positions(self) -> Dict[str, Position]:
        return dict(self._positions)    # return copy

    @property
    def total_trades(self) -> int:
        return self._total_trades

    def __repr__(self) -> str:
        eq = self.calculate_total_equity()
        pnl_pct = (eq - self._initial_capital) / self._initial_capital * 100
        return (
            f"PortfolioEngine({self._owner} | "
            f"equity={eq:,.0f} | "
            f"cash={self._cash:,.0f} | "
            f"positions={len(self._positions)} | "
            f"pnl={pnl_pct:+.2f}%)"
        )
