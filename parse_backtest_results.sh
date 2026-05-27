#!/bin/bash

# Parse backtest_summary.json and generate report statistics

SUMMARY_FILE="data/backtest/backtest_summary.json"

if [ ! -f "$SUMMARY_FILE" ]; then
    echo "✗ Backtest summary not found: $SUMMARY_FILE"
    exit 1
fi

echo "📊 Q1 2026 Backtest Results Analysis"
echo "===================================="
echo ""

# Check if we can use Python for JSON parsing
if command -v python3 &> /dev/null; then
    python3 << 'PYTHON_SCRIPT'
import json
from pathlib import Path
from collections import defaultdict

try:
    with open("data/backtest/backtest_summary.json") as f:
        data = json.load(f)

    # Basic statistics
    total_days = len(data)
    error_days = sum(1 for d in data if d.get("errors"))

    print(f"Total Days: {total_days}")
    print(f"Error Days: {error_days}")
    print(f"Success Rate: {(total_days - error_days) / total_days * 100:.1f}%")
    print("")

    # AI performance
    ai_stats = defaultdict(lambda: {"pnl": 0, "wins": 0, "losses": 0, "sessions": 0, "max_equity": 100000})

    for day in data:
        if day.get("errors"):
            continue

        portfolio = day.get("portfolio", {})
        for ai_name, sessions in portfolio.items():
            for session_name, sess_data in sessions.items():
                pnl = sess_data.get("pnl_pct", 0)
                equity = sess_data.get("equity", 100000)

                ai_stats[ai_name]["pnl"] += pnl
                ai_stats[ai_name]["sessions"] += 1
                ai_stats[ai_name]["max_equity"] = equity

                if pnl > 0:
                    ai_stats[ai_name]["wins"] += 1
                elif pnl < 0:
                    ai_stats[ai_name]["losses"] += 1

    print("AI Performance Summary")
    print("-" * 60)
    print(f"{'AI':<20} {'Total P&L':>12} {'Win%':>8} {'Avg Daily':>10} {'Final Equity':>12}")
    print("-" * 60)

    for ai in ["EmotionalAI", "StatisticalAI", "SwingAI", "HunterAI"]:
        if ai not in ai_stats:
            continue

        stats = ai_stats[ai]
        total_pnl = stats["pnl"]
        sessions = stats["sessions"]
        wins = stats["wins"]
        win_pct = (wins / sessions * 100) if sessions > 0 else 0
        avg_daily = (total_pnl / sessions) if sessions > 0 else 0
        final_eq = stats["max_equity"]

        print(f"{ai:<20} {total_pnl:>+11.2f}% {win_pct:>7.1f}% {avg_daily:>+9.3f}% {final_eq:>12,.0f}")

    # Market context
    print("")
    print("Macro Environment Summary")
    print("-" * 60)

    ndx_vals = [d["macro"]["ndx_pct"] for d in data if not d.get("errors") and "macro" in d]
    spx_vals = [d["macro"]["spx_pct"] for d in data if not d.get("errors") and "macro" in d]
    vix_vals = [d["macro"]["vix_level"] for d in data if not d.get("errors") and "macro" in d]
    sentiment_vals = [d["macro"]["us_sentiment"] for d in data if not d.get("errors") and "macro" in d]

    if ndx_vals:
        print(f"NDX Avg Change: {sum(ndx_vals) / len(ndx_vals):+.2f}%")
    if spx_vals:
        print(f"SPX Avg Change: {sum(spx_vals) / len(spx_vals):+.2f}%")
    if vix_vals:
        print(f"VIX Avg Level: {sum(vix_vals) / len(vix_vals):.1f}")
    if sentiment_vals:
        print(f"US Sentiment Avg: {sum(sentiment_vals) / len(sentiment_vals):.3f}")

except Exception as e:
    print(f"Error parsing results: {e}")
    import traceback
    traceback.print_exc()

PYTHON_SCRIPT
else
    echo "Python not available for detailed analysis"
    echo "Basic counts:"
    grep -c '"date"' "$SUMMARY_FILE" || echo "0 days"
fi
