"""The one entry point: update all prices, run the data-quality checks, write a report.

Run:  python -m pipeline.update
The dashboard's "Update prices" button (Phase 4) will call run_update().
"""
import logging
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from pipeline.db import get_engine, read_query
from pipeline.prices import IST, update_all_prices

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
REPORT_FILE = ROOT / "data" / "reports" / "dq_report.md"
LOG_FILE = ROOT / "logs" / "pipeline.log"
DQ_CHECKS = {
    "dq_missing_dates": "Trading days with no price",
    "dq_price_jumps": "Day-to-day moves over 20%",
    "dq_stale_prices": "Instruments with old or missing prices",
}


def setup_logging():
    """Log to the screen and to logs/pipeline.log."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(LOG_FILE, encoding="utf-8")],
    )


def run_dq_checks(engine):
    """Run each data-quality SQL file. Returns {check name: DataFrame of problems}."""
    with engine.connect() as conn:
        return {name: pd.read_sql(read_query(name), conn) for name in DQ_CHECKS}


def build_report(started_at, summaries, dq_results):
    """A short Markdown report: what was fetched, what was skipped, what looks wrong."""
    lines = [f"# Data quality report", "", f"Run at: {started_at:%Y-%m-%d %H:%M} IST", "",
             "## Price update", "", "| Series | Status | Rows saved | From |", "|---|---|---|---|"]
    for s in summaries:
        lines.append(f"| {s['series']} | {s['status']} | {s['rows_saved']} | {s.get('fetched_from', '')} |")

    issues = [issue for s in summaries for issue in s["issues"]]
    errors = [f"{s['series']}: {s['error']}" for s in summaries if s["status"] == "FAILED"]
    lines += ["", "## Rows rejected while loading", ""]
    lines += [f"- {item}" for item in errors + issues] or ["None."]

    for name, title in DQ_CHECKS.items():
        result = dq_results[name]
        lines += ["", f"## {title} (`sql/queries/{name}.sql`)", ""]
        lines += ["```", result.to_string(index=False), "```"] if len(result) else ["None found."]
    return "\n".join(lines) + "\n"


def run_update(engine=None):
    """Fetch new prices, check data quality and write the report. Returns (summaries, dq_results)."""
    engine = engine or get_engine()
    started_at = datetime.now(IST)
    log.info("Price update started")
    summaries = update_all_prices(engine)
    dq_results = run_dq_checks(engine)
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(build_report(started_at, summaries, dq_results), encoding="utf-8")
    log.info("Done. Report written to %s", REPORT_FILE)
    return summaries, dq_results


if __name__ == "__main__":
    setup_logging()
    summaries, _ = run_update()
    failed = [s["series"] for s in summaries if s["status"] == "FAILED"]
    if failed:
        log.error("These series failed: %s", ", ".join(failed))
        sys.exit(1)
