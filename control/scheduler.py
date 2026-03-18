# =============================================================================
# control/scheduler.py
# The brain of the entire system.
#
# Responsibilities:
#   - Own and drive the long-running loop (up to 10 hours)
#   - Maintain the state machine: NORMAL → SLOW → PAUSE → RECOVERY → NORMAL
#   - Track rolling health score (weighted, last 10 iterations)
#   - Implement circuit breaker (consecutive failures threshold)
#   - Decide delays between iterations based on current mode
#   - Trigger browser restarts between iterations (never mid-scrape)
#   - Pass ScrapeResult to storage
#   - Log per-iteration and hourly summaries
#
# Does NOT:
#   - Execute scraping (that's error_handler → scraper)
#   - Extract or validate data
#   - Manage browser directly (uses browser_manager.should_restart())
# =============================================================================

import asyncio
import random
import time
from collections import deque
from pathlib import Path
from typing import Deque, List

from config.base_config import BaseConfig
from config.storage_config import StorageConfig
from constants import (
    MODE_NORMAL, MODE_SLOW, MODE_PAUSE, MODE_RECOVERY,
    STATUS_SUCCESS, STATUS_PARTIAL, STATUS_FAILURE, STATUS_BLOCK,
    HEALTH_WEIGHT_SUCCESS, HEALTH_WEIGHT_PARTIAL,
    HEALTH_WEIGHT_FAILURE, HEALTH_WEIGHT_BLOCK,
    HEALTH_THRESHOLD_NORMAL, HEALTH_THRESHOLD_SLOW,
    ANOMALY_SOFT, ANOMALY_HARD,
)
from control.error_handler import ErrorHandler
from core.anomaly_detector import AnomalyDetector
from core.browser_manager import BrowserManager
from core.scrape_result import ScrapeResult
from monitoring.alerter import Alerter
from monitoring.logger import (
    get_logger, log_iteration, log_browser_event,
    log_hourly_summary, log_error,
)
from monitoring.metrics_exporter import MetricsExporter
from monitoring.quality_tracker import QualityTracker
from storage.storage_manager import StorageManager
from targets.base_target import BaseTarget

logger = get_logger("scheduler")


class Scheduler:
    """
    Long-running control loop.

    State machine transitions:
        NORMAL   → SLOW      : health drops below HEALTH_THRESHOLD_NORMAL (0.7)
        SLOW     → PAUSE     : health drops below HEALTH_THRESHOLD_SLOW (0.4)
                               OR circuit breaker trips
        PAUSE    → RECOVERY  : after cooldown period
        RECOVERY → NORMAL    : after recovery_ramp_steps consecutive successes
        RECOVERY → PAUSE     : health drops again during recovery
    """

    def __init__(
        self,
        error_handler: ErrorHandler,
        browser_manager: BrowserManager,
        storage_manager: StorageManager,
        target: BaseTarget,
        config: BaseConfig,
        storage_config: StorageConfig = None,
    ):
        self._handler         = error_handler
        self._browser_manager = browser_manager
        self._storage         = storage_manager
        self._target          = target
        self._config          = config

        # --- v2.2 modules ---
        self._anomaly_detector = AnomalyDetector()
        self._metrics          = MetricsExporter(target.name)
        self._quality_tracker  = QualityTracker(
            db_path="data/scraper_results.db",
            target_name=target.name,
        )
        self._alerter = Alerter(
            enabled=config.alerts.enabled,
            telegram_token=config.alerts.telegram_token,
            telegram_chat_id=config.alerts.telegram_chat_id,
            target_name=target.name,
        )

        # --- State ---
        self._mode: str = MODE_NORMAL

        # --- Health score (rolling window) ---
        self._health_window: Deque[float] = deque(
            maxlen=config.scheduler.health_window_size
        )

        # --- Counters ---
        self._iteration:            int = 0
        self._consecutive_failures: int = 0
        self._recovery_steps:       int = 0

        # --- Timing ---
        self._start_time:        float = 0.0
        self._last_summary_time: float = 0.0
        self._hour_counter:      int   = 0

        # --- Stats for hourly summary ---
        self._hour_successes: int = 0
        self._hour_failures:  int = 0
        self._hour_blocks:    int = 0

    # -------------------------------------------------------------------------
    # Public: Main Loop
    # -------------------------------------------------------------------------

    async def run(self) -> None:
        """
        Entry point. Runs the full scraping session.
        Stops when max_runtime is reached or KeyboardInterrupt.
        """
        self._start_time        = time.time()
        self._last_summary_time = time.time()

        logger.info(
            f"Scheduler started | target={self._target.name} | "
            f"max_runtime={self._config.scheduler.max_runtime/3600:.1f}h | "
            f"mode={self._mode}"
        )

        try:
            await self._loop()
        except KeyboardInterrupt:
            logger.info("KeyboardInterrupt received — shutting down gracefully")
        except Exception as e:
            log_error(logger, e, "scheduler_main_loop")
        finally:
            await self._shutdown()

    # -------------------------------------------------------------------------
    # Internal: Core Loop
    # -------------------------------------------------------------------------

    async def _loop(self) -> None:
        """The main iteration loop."""

        url_cycle = self._get_url_cycle()

        while not self._is_runtime_exceeded():

            # --- Hourly summary check ---
            self._maybe_log_hourly_summary()

            # --- Get next URL ---
            url = next(url_cycle)
            self._iteration += 1

            # --- Browser restart check (between iterations only) ---
            await self._maybe_restart_browser()

            # --- Execute scrape via error_handler ---
            result = await self._handler.execute(
                url=url,
                target=self._target,
                iteration=self._iteration,
            )

            # Attach current mode and health to result
            result.mode         = self._mode
            result.health_score = self._current_health()

            # --- Update health score ---
            self._update_health(result.status)

            # --- Update consecutive failure counter ---
            self._update_consecutive_failures(result.status)

            # --- State machine transition ---
            self._transition_mode(result)

            # --- Log iteration ---
            log_iteration(
                logger,
                iteration=self._iteration,
                status=result.status,
                url=url,
                response_time=result.response_time,
                mode=self._mode,
                health=self._current_health(),
            )

            # --- Update hourly counters ---
            self._update_hour_stats(result.status)

            # --- Record metrics for this iteration ---
            self._metrics.record(
                status=result.status,
                response_time=result.response_time,
                health_score=self._current_health(),
                mode=self._mode,
            )

            # --- Persist result ---
            await self._storage.save(result)

            # --- Apply delay before next iteration ---
            await self._apply_delay(result)

    # -------------------------------------------------------------------------
    # Internal: State Machine
    # -------------------------------------------------------------------------

    def _transition_mode(self, result: ScrapeResult) -> None:
        """
        Decide whether to change mode based on current health,
        result status, and anomaly severity.
        Called after every iteration.
        """
        health   = self._current_health()
        anomaly  = getattr(result, 'anomaly_severity', 'none')

        if self._mode == MODE_NORMAL:
            if anomaly == ANOMALY_HARD:
                self._mode = MODE_PAUSE
                logger.warning(f"→ PAUSE MODE (hard anomaly detected)")
            elif health < HEALTH_THRESHOLD_NORMAL or anomaly == ANOMALY_SOFT:
                self._mode = MODE_SLOW
                logger.warning(f"→ SLOW MODE (health={health:.2f} anomaly={anomaly})")

        elif self._mode == MODE_SLOW:
            if anomaly == ANOMALY_HARD or health < HEALTH_THRESHOLD_SLOW \
                    or self._circuit_breaker_tripped():
                self._mode = MODE_PAUSE
                logger.warning(
                    f"→ PAUSE MODE (health={health:.2f}, "
                    f"consecutive_failures={self._consecutive_failures}, "
                    f"anomaly={anomaly})"
                )
                if self._config.alerts.alert_on_circuit_breaker and \
                        self._circuit_breaker_tripped():
                    self._alerter.alert_circuit_breaker(
                        self._consecutive_failures, self._mode
                    )
            elif health >= HEALTH_THRESHOLD_NORMAL and anomaly == 'none':
                self._mode = MODE_NORMAL
                logger.info(f"→ NORMAL MODE (health recovered to {health:.2f})")

        elif self._mode == MODE_PAUSE:
            pass  # PAUSE → RECOVERY handled in _apply_delay

        elif self._mode == MODE_RECOVERY:
            if result.status in (STATUS_SUCCESS, STATUS_PARTIAL):
                self._recovery_steps += 1
                logger.info(
                    f"Recovery step {self._recovery_steps}/"
                    f"{self._config.scheduler.recovery_ramp_steps}"
                )
                if self._recovery_steps >= self._config.scheduler.recovery_ramp_steps:
                    self._mode = MODE_NORMAL
                    self._recovery_steps = 0
                    self._consecutive_failures = 0
                    logger.info("→ NORMAL MODE (recovery complete)")
            elif result.is_blocked() or result.is_failure() \
                    or anomaly == ANOMALY_HARD:
                self._mode = MODE_PAUSE
                self._recovery_steps = 0
                logger.warning("→ PAUSE MODE (failed during recovery)")

        # Health drop alert
        if health < self._config.alerts.health_alert_threshold \
                and self._config.alerts.alert_on_health_drop:
            self._alerter.alert_health_drop(health, self._mode)

    def _circuit_breaker_tripped(self) -> bool:
        """Circuit breaker: too many consecutive failures."""
        return (
            self._consecutive_failures
            >= self._config.scheduler.circuit_breaker_threshold
        )

    # -------------------------------------------------------------------------
    # Internal: Delays
    # -------------------------------------------------------------------------

    async def _apply_delay(self, result: ScrapeResult) -> None:
        """
        Wait before the next iteration.
        Delay length depends on current mode.
        PAUSE mode enters full cooldown then transitions to RECOVERY.
        """
        d = self._config.delay

        if self._mode == MODE_NORMAL:
            wait = random.uniform(d.normal_min, d.normal_max)

        elif self._mode == MODE_SLOW:
            wait = random.uniform(d.slow_min, d.slow_max)

        elif self._mode == MODE_PAUSE:
            logger.warning(
                f"PAUSE MODE — cooling down for {d.pause_duration:.0f}s "
                f"({d.pause_duration/60:.1f} minutes)"
            )
            await asyncio.sleep(d.pause_duration)
            self._mode = MODE_RECOVERY
            self._recovery_steps = 0
            logger.info("→ RECOVERY MODE (cooldown complete)")
            return

        elif self._mode == MODE_RECOVERY:
            # Gradual ramp: 50% of slow delay → 75% → back to normal
            ramp_factor = 0.5 + (0.5 * self._recovery_steps /
                                  max(self._config.scheduler.recovery_ramp_steps, 1))
            wait = random.uniform(d.slow_min, d.slow_max) * ramp_factor
        else:
            wait = random.uniform(d.normal_min, d.normal_max)

        logger.debug(f"Waiting {wait:.1f}s before next iteration")
        await asyncio.sleep(wait)

    # -------------------------------------------------------------------------
    # Internal: Health Score
    # -------------------------------------------------------------------------

    def _update_health(self, status: str) -> None:
        """Add weighted score to rolling health window."""
        weights = {
            STATUS_SUCCESS: HEALTH_WEIGHT_SUCCESS,
            STATUS_PARTIAL: HEALTH_WEIGHT_PARTIAL,
            STATUS_FAILURE: HEALTH_WEIGHT_FAILURE,
            STATUS_BLOCK:   HEALTH_WEIGHT_BLOCK,
        }
        score = weights.get(status, HEALTH_WEIGHT_FAILURE)
        self._health_window.append(score)

    def _current_health(self) -> float:
        """
        Normalized rolling health score: 0.0 (worst) to 1.0 (best).
        Returns 1.0 if no data yet (assume healthy at start).
        """
        if not self._health_window:
            return 1.0
        raw = sum(self._health_window) / len(self._health_window)
        # Normalize from [-2, 1] range to [0, 1]
        normalized = (raw + 2.0) / 3.0
        return round(max(0.0, min(1.0, normalized)), 3)

    def _update_consecutive_failures(self, status: str) -> None:
        if status in (STATUS_FAILURE, STATUS_BLOCK):
            self._consecutive_failures += 1
        else:
            self._consecutive_failures = 0

    # -------------------------------------------------------------------------
    # Internal: Utilities
    # -------------------------------------------------------------------------

    def _is_runtime_exceeded(self) -> bool:
        elapsed = time.time() - self._start_time
        if elapsed >= self._config.scheduler.max_runtime:
            logger.info(
                f"Max runtime reached: {elapsed/3600:.2f}h — stopping"
            )
            return True
        return False

    def _get_url_cycle(self):
        """Infinite cycle through target URLs."""
        import itertools
        return itertools.cycle(self._target.urls)

    async def _maybe_restart_browser(self) -> None:
        """Restart browser if scheduled interval has passed."""
        if self._browser_manager.should_restart():
            logger.info("Scheduled browser restart triggered")
            await self._browser_manager.restart()

    def _maybe_log_hourly_summary(self) -> None:
        """Log summary every hour."""
        now = time.time()
        if now - self._last_summary_time >= self._config.scheduler.summary_interval:
            self._hour_counter += 1
            log_hourly_summary(
                logger,
                hour=self._hour_counter,
                total_iterations=self._iteration,
                successes=self._hour_successes,
                failures=self._hour_failures,
                blocks=self._hour_blocks,
                avg_health=self._current_health(),
                current_mode=self._mode,
            )
            self._last_summary_time = now
            # Reset hourly counters
            self._hour_successes = 0
            self._hour_failures  = 0
            self._hour_blocks    = 0

    def _update_hour_stats(self, status: str) -> None:
        if status == STATUS_SUCCESS:
            self._hour_successes += 1
        elif status == STATUS_FAILURE:
            self._hour_failures += 1
        elif status == STATUS_BLOCK:
            self._hour_blocks += 1

    async def _shutdown(self) -> None:
        """Final cleanup — exports metrics, runs quality check, sends alert."""
        elapsed = time.time() - self._start_time

        logger.info(
            f"Session ended | total_iterations={self._iteration} | "
            f"runtime={elapsed/3600:.2f}h | final_mode={self._mode} | "
            f"final_health={self._current_health():.2f}"
        )

        # --- Export metrics ---
        try:
            metrics = self._metrics.export(
                final_mode=self._mode,
                final_health=self._current_health(),
            )
        except Exception as e:
            log_error(logger, e, "metrics_export")
            metrics = {}

        # --- Quality analysis + drift detection ---
        try:
            quality_report = self._quality_tracker.analyse()
            if quality_report.get("drift_detected") and \
                    self._config.alerts.alert_on_schema_drift:
                self._alerter.alert_schema_drift(
                    quality_report.get("drift_fields", [])
                )
        except Exception as e:
            log_error(logger, e, "quality_tracker")

        # --- Session end alert ---
        try:
            if self._config.alerts.alert_on_session_end and metrics:
                self._alerter.alert_session_end(metrics)
        except Exception as e:
            log_error(logger, e, "session_end_alert")

        # --- Save session summary to file ---
        try:
            self._save_session_summary(metrics, elapsed)
        except Exception as e:
            log_error(logger, e, "session_summary")

    def _save_session_summary(self, metrics: dict, elapsed: float) -> None:
        """Write human-readable session summary to data/session_summary.txt."""
        Path("data").mkdir(exist_ok=True)
        lines = [
            "=" * 55,
            f"  SESSION SUMMARY",
            "=" * 55,
            f"  Target          : {self._target.name}",
            f"  Runtime         : {elapsed/3600:.3f}h ({elapsed:.0f}s)",
            f"  Total iterations: {self._iteration}",
            f"  Success rate    : {metrics.get('success_rate', 0):.0%}",
            f"  Avg health      : {metrics.get('avg_health_score', 0):.3f}",
            f"  Final mode      : {self._mode}",
            f"  Mode dist       : {metrics.get('mode_distribution', {})}",
            "=" * 55,
        ]
        summary_text = "\n".join(lines)
        with open("data/session_summary.txt", "w", encoding="utf-8") as f:
            f.write(summary_text)
        logger.info("Session summary saved → data/session_summary.txt")
