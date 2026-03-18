# =============================================================================
# monitoring/metrics_exporter.py
# Exports session metrics at the end of every run.
#
# Outputs:
#   data/metrics.json       → latest session (overwritten each run)
#   data/metrics_history.jsonl → one line per session (append-only)
#
# Called by scheduler._shutdown() after every session.
# =============================================================================

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List
from monitoring.logger import get_logger

logger = get_logger("metrics_exporter")

METRICS_JSON_PATH   = Path("data/metrics.json")
METRICS_JSONL_PATH  = Path("data/metrics_history.jsonl")


class MetricsExporter:
    """
    Collects session stats and exports to JSON + JSONL at session end.
    Instantiated once in scheduler, updated each iteration.
    """

    def __init__(self, target_name: str):
        self._target       = target_name
        self._session_id   = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        self._start_time   = datetime.now()

        # Counters
        self._iterations   = 0
        self._successes    = 0
        self._partials     = 0
        self._failures     = 0
        self._blocks       = 0

        # Response time tracking
        self._response_times: List[float] = []

        # Health score tracking
        self._health_scores: List[float]  = []

        # Mode time tracking
        self._mode_counts: Dict[str, int] = {
            "NORMAL": 0, "SLOW": 0, "PAUSE": 0, "RECOVERY": 0
        }

        Path("data").mkdir(exist_ok=True)

    def record(self, status: str, response_time: float,
               health_score: float, mode: str) -> None:
        """Called by scheduler after every iteration."""
        self._iterations += 1

        if status == "success":   self._successes += 1
        elif status == "partial": self._partials  += 1
        elif status == "failure": self._failures  += 1
        elif status == "block":   self._blocks    += 1

        self._response_times.append(response_time)
        self._health_scores.append(health_score)

        if mode in self._mode_counts:
            self._mode_counts[mode] += 1

    def export(self, final_mode: str, final_health: float) -> Dict:
        """
        Build metrics dict, write JSON + JSONL, print summary.
        Returns the metrics dict.
        """
        end_time    = datetime.now()
        runtime_sec = (end_time - self._start_time).total_seconds()

        success_rate = (
            round(self._successes / self._iterations, 3)
            if self._iterations > 0 else 0.0
        )
        avg_response = (
            round(sum(self._response_times) / len(self._response_times), 2)
            if self._response_times else 0.0
        )
        avg_health = (
            round(sum(self._health_scores) / len(self._health_scores), 3)
            if self._health_scores else 0.0
        )

        # Mode distribution as percentages
        mode_dist = {}
        for mode, count in self._mode_counts.items():
            pct = (count / self._iterations * 100) if self._iterations > 0 else 0
            mode_dist[mode] = f"{pct:.1f}%"

        metrics = {
            "session_id":        self._session_id,
            "target":            self._target,
            "start_time":        self._start_time.isoformat(),
            "end_time":          end_time.isoformat(),
            "runtime_seconds":   round(runtime_sec, 1),
            "runtime_hours":     round(runtime_sec / 3600, 3),
            "total_iterations":  self._iterations,
            "successes":         self._successes,
            "partials":          self._partials,
            "failures":          self._failures,
            "blocks":            self._blocks,
            "success_rate":      success_rate,
            "avg_response_time": avg_response,
            "avg_health_score":  avg_health,
            "final_health":      final_health,
            "final_mode":        final_mode,
            "mode_distribution": mode_dist,
        }

        # Write latest metrics
        with open(METRICS_JSON_PATH, "w") as f:
            json.dump(metrics, f, indent=2)

        # Append to history (one JSON line per session)
        with open(METRICS_JSONL_PATH, "a") as f:
            f.write(json.dumps(metrics) + "\n")

        # Print clean summary
        self._print_summary(metrics)
        logger.info(
            f"Metrics exported → {METRICS_JSON_PATH} + {METRICS_JSONL_PATH}"
        )

        return metrics

    def _print_summary(self, m: Dict) -> None:
        logger.info(
            f"\n"
            f"  ╔══════════════════════════════════════════╗\n"
            f"  ║         SESSION SUMMARY                  ║\n"
            f"  ╠══════════════════════════════════════════╣\n"
            f"  ║  Target         : {m['target']:<23}║\n"
            f"  ║  Session ID     : {m['session_id']:<23}║\n"
            f"  ║  Runtime        : {m['runtime_hours']:.2f}h ({m['runtime_seconds']:.0f}s){' '*12}║\n"
            f"  ║  Iterations     : {m['total_iterations']:<23}║\n"
            f"  ║  Success rate   : {m['success_rate']*100:.1f}%{' '*20}║\n"
            f"  ║  Avg resp time  : {m['avg_response_time']:.2f}s{' '*20}║\n"
            f"  ║  Avg health     : {m['avg_health_score']:.3f}{' '*20}║\n"
            f"  ║  Final mode     : {m['final_mode']:<23}║\n"
            f"  ╚══════════════════════════════════════════╝"
        )
