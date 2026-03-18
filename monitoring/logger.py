# =============================================================================
# monitoring/logger.py
# Centralized logging utility for the scraper system.
#
# Responsibilities:
#   - Provide a named logger to every module
#   - Log iteration results      (called by scheduler)
#   - Log retry attempts         (called by error_handler)
#   - Log browser events         (called by browser_manager)
#   - Log hourly summaries       (called by scheduler)
#   - Log full error detail      (called by any module)
#
# Does NOT:
#   - Contain any scraping logic
#   - Make any decisions
#   - Hold any state
# =============================================================================

import logging
import sys
from datetime import datetime
from pathlib import Path
from constants import LOG_ITERATION, LOG_RETRY, LOG_BROWSER, LOG_SUMMARY, LOG_ERROR


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def _build_file_handler(filename: str, level: int) -> logging.FileHandler:
    handler = logging.FileHandler(LOG_DIR / filename, encoding="utf-8")
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
    return handler


def _build_console_handler(level: int) -> logging.StreamHandler:
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
    return handler


def get_logger(module_name: str) -> logging.Logger:
    """
    Returns a named logger for the given module.
    Each module calls this once at the top of the file.

    Usage:
        from monitoring.logger import get_logger
        logger = get_logger("scheduler")
    """
    logger = logging.getLogger(module_name)

    # Prevent duplicate handlers if called multiple times
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    # All logs → main log file
    logger.addHandler(_build_file_handler("scraper.log", logging.DEBUG))

    # Errors only → separate error file for fast debugging
    logger.addHandler(_build_file_handler("errors.log", logging.ERROR))

    # INFO and above → console
    logger.addHandler(_build_console_handler(logging.INFO))

    # Don't propagate to root logger
    logger.propagate = False

    return logger


# ---------------------------------------------------------------------------
# Structured Log Helpers
# ---------------------------------------------------------------------------

def log_iteration(logger: logging.Logger, iteration: int, status: str,
                  url: str, response_time: float, mode: str, health: float) -> None:
    """Called by scheduler after every scrape cycle."""
    logger.info(
        f"[{LOG_ITERATION}] iter={iteration} | status={status} | "
        f"mode={mode} | health={health:.2f} | "
        f"response_time={response_time:.2f}s | url={url}"
    )


def log_retry(logger: logging.Logger, attempt: int, max_attempts: int,
              wait_seconds: float, reason: str) -> None:
    """Called by error_handler before each retry attempt."""
    logger.warning(
        f"[{LOG_RETRY}] attempt={attempt}/{max_attempts} | "
        f"wait={wait_seconds:.1f}s | reason={reason}"
    )


def log_browser_event(logger: logging.Logger, event: str, detail: str = "") -> None:
    """Called by browser_manager for browser lifecycle events."""
    logger.info(f"[{LOG_BROWSER}] event={event} | {detail}")


def log_error(logger: logging.Logger, error: Exception, context: str = "") -> None:
    """Called by any module to log full error detail with traceback."""
    logger.error(
        f"[{LOG_ERROR}] context={context} | error={type(error).__name__}: {error}",
        exc_info=True
    )


def log_hourly_summary(logger: logging.Logger, hour: int, total_iterations: int,
                       successes: int, failures: int, blocks: int,
                       avg_health: float, current_mode: str) -> None:
    """Called by scheduler every 60 minutes."""
    logger.info(
        f"[{LOG_SUMMARY}] ── HOUR {hour} SUMMARY ──────────────────────────\n"
        f"  Total iterations : {total_iterations}\n"
        f"  Successes        : {successes}\n"
        f"  Failures         : {failures}\n"
        f"  Blocks           : {blocks}\n"
        f"  Avg health score : {avg_health:.2f}\n"
        f"  Current mode     : {current_mode}\n"
        f"  Logged at        : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"  ─────────────────────────────────────────────────"
    )
