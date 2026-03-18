# =============================================================================
# monitoring/quality_tracker.py
# Tracks per-field extraction rates and detects schema drift.
#
# Responsibilities:
#   - Calculate extraction rate per field per session
#   - Compare current session vs previous session
#   - Flag fields that dropped more than SCHEMA_DRIFT_THRESHOLD (0.2 = 20%)
#   - Save quality report to data/quality_report.json
#
# Does NOT:
#   - Extract data (extractor.py)
#   - Send alerts (alerter.py does that using our report)
#   - Make scraping decisions
# =============================================================================

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from constants import SCHEMA_DRIFT_THRESHOLD, MIN_SESSIONS_FOR_DRIFT
from monitoring.logger import get_logger

logger = get_logger("quality_tracker")

QUALITY_REPORT_PATH  = Path("data/quality_report.json")
QUALITY_HISTORY_PATH = Path("data/quality_history.jsonl")


class QualityTracker:
    """
    Analyses per-field extraction rates from SQLite after each session.
    Detects schema drift by comparing against the previous session.
    """

    def __init__(self, db_path: str, target_name: str):
        self._db_path    = db_path
        self._target     = target_name
        Path("data").mkdir(exist_ok=True)

    def analyse(self) -> Dict:
        """
        Run full quality analysis for the target.
        Returns a quality report dict.
        Called by scheduler at session end.
        """
        sessions = self._load_sessions()

        if not sessions:
            logger.info("No sessions found in DB — skipping quality analysis")
            return {}

        # Current session = most recent unique session block
        current  = self._get_session_stats(sessions, session_index=0)
        previous = self._get_session_stats(sessions, session_index=1)

        drift_fields = []
        if previous and len(sessions) >= MIN_SESSIONS_FOR_DRIFT:
            drift_fields = self._detect_drift(current, previous)

        report = {
            "timestamp":      datetime.now().isoformat(),
            "target":         self._target,
            "current_session": current,
            "previous_session": previous,
            "drift_detected": len(drift_fields) > 0,
            "drift_fields":   drift_fields,
            "threshold_used": SCHEMA_DRIFT_THRESHOLD,
        }

        self._save_report(report)
        self._log_summary(report)

        return report

    # -------------------------------------------------------------------------
    # Data loading
    # -------------------------------------------------------------------------

    def _load_sessions(self) -> List[Dict]:
        """Load all rows from SQLite grouped by iteration reset points."""
        try:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT iteration, status, data, timestamp
                FROM scrape_results
                WHERE target_name = ?
                ORDER BY rowid DESC
            """, (self._target,)).fetchall()
            conn.close()
            return [dict(r) for r in rows]
        except Exception as e:
            logger.error(f"Failed to load sessions from DB: {e}")
            return []

    def _get_session_stats(
        self, rows: List[Dict], session_index: int
    ) -> Optional[Dict]:
        """
        Split rows into sessions by detecting iteration counter resets.
        session_index=0 → most recent session
        session_index=1 → previous session
        """
        sessions = self._split_into_sessions(rows)
        if session_index >= len(sessions):
            return None
        return self._calc_field_rates(sessions[session_index])

    def _split_into_sessions(self, rows: List[Dict]) -> List[List[Dict]]:
        """
        Detect session boundaries by finding where iteration resets to 1.
        Each reset = new session.
        """
        sessions   = []
        current    = []
        prev_iter  = None

        for row in rows:
            iter_num = row["iteration"]
            if prev_iter is not None and iter_num > prev_iter:
                # Iteration went up — new session boundary
                if current:
                    sessions.append(current)
                current = []
            current.append(row)
            prev_iter = iter_num

        if current:
            sessions.append(current)

        return sessions

    # -------------------------------------------------------------------------
    # Field rate calculation
    # -------------------------------------------------------------------------

    def _calc_field_rates(self, rows: List[Dict]) -> Dict:
        """
        Calculate per-field extraction success rate for a session.
        A field is 'extracted' if its value in data is non-empty.
        """
        if not rows:
            return {}

        total     = len(rows)
        field_hits: Dict[str, int] = {}

        for row in rows:
            try:
                data = eval(row["data"]) if isinstance(row["data"], str) else row["data"]
                if not isinstance(data, dict):
                    continue
                for field, value in data.items():
                    if value and value != "None" and value != [] and value != "[]":
                        field_hits[field] = field_hits.get(field, 0) + 1
            except Exception:
                continue

        rates = {
            field: round(hits / total, 3)
            for field, hits in field_hits.items()
        }
        rates["_total_rows"] = total
        return rates

    # -------------------------------------------------------------------------
    # Drift detection
    # -------------------------------------------------------------------------

    def _detect_drift(
        self, current: Dict, previous: Dict
    ) -> List[Dict]:
        """
        Compare current vs previous session field rates.
        Flag any field where rate dropped by more than SCHEMA_DRIFT_THRESHOLD.
        """
        drift_fields = []

        for field, prev_rate in previous.items():
            if field.startswith("_"):
                continue
            curr_rate = current.get(field, 0.0)
            drop      = prev_rate - curr_rate

            if drop > SCHEMA_DRIFT_THRESHOLD:
                drift_fields.append({
                    "field":         field,
                    "previous_rate": prev_rate,
                    "current_rate":  curr_rate,
                    "drop":          round(drop, 3),
                })
                logger.warning(
                    f"SCHEMA_DRIFT | field='{field}' | "
                    f"prev={prev_rate:.0%} → curr={curr_rate:.0%} "
                    f"(drop={drop:.0%})"
                )

        return drift_fields

    # -------------------------------------------------------------------------
    # Output
    # -------------------------------------------------------------------------

    def _save_report(self, report: Dict) -> None:
        """Save latest report + append to history."""
        try:
            with open(QUALITY_REPORT_PATH, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2)

            with open(QUALITY_HISTORY_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(report) + "\n")

            logger.info(f"Quality report saved → {QUALITY_REPORT_PATH}")
        except Exception as e:
            logger.error(f"Failed to save quality report: {e}")

    def _log_summary(self, report: Dict) -> None:
        """Log clean quality summary."""
        curr = report.get("current_session", {})
        total = curr.get("_total_rows", 0)

        logger.info(
            f"[QUALITY] target={self._target} | "
            f"rows={total} | "
            f"fields={len([k for k in curr if not k.startswith('_')])} | "
            f"drift={'YES ⚠' if report['drift_detected'] else 'no'}"
        )

        if report["drift_fields"]:
            for f in report["drift_fields"]:
                logger.warning(
                    f"[DRIFT] field='{f['field']}' | "
                    f"{f['previous_rate']:.0%} → {f['current_rate']:.0%}"
                )
