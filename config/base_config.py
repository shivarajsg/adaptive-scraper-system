# =============================================================================
# config/base_config.py
# Global configuration for the entire scraper system.
#
# Responsibilities:
#   - Define all tunable parameters in one place
#   - No logic, no imports from project modules
#   - Every module reads from here — nothing hardcoded elsewhere
# =============================================================================

from dataclasses import dataclass, field
from typing import Tuple


@dataclass
class DelayConfig:
    """Controls all timing/delay behavior."""

    # Normal mode: random delay range between requests (seconds)
    normal_min: float = 2.0
    normal_max: float = 5.0

    # Slow mode: increased delays
    slow_min: float = 5.0
    slow_max: float = 15.0

    # Recovery mode: gradual ramp delays
    recovery_min: float = 3.0
    recovery_max: float = 8.0

    # Pause mode: full cooldown duration (seconds)
    pause_duration: float = 600.0   # 10 minutes

    # Per-iteration response time threshold —
    # if response takes longer than this, treat as soft failure
    response_time_threshold: float = 15.0


@dataclass
class RetryConfig:
    """Controls retry and backoff behavior (used by error_handler)."""

    max_attempts: int   = 3
    base_wait: float    = 2.0     # seconds — doubles each attempt
    max_wait: float     = 60.0    # cap so it doesn't wait forever
    jitter_max: float   = 1.0     # random extra seconds added to each wait


@dataclass
class BrowserConfig:
    """Controls browser lifecycle (used by browser_manager)."""

    # How often to restart the browser (seconds) — between iterations only
    restart_interval: float = 7200.0   # 2 hours = 7200 seconds

    # Playwright browser type
    browser_type: str = "chromium"

    # Run browser without visible window
    headless: bool = True

    # Browser launch timeout (ms)
    launch_timeout: int = 30_000

    # Page navigation timeout (ms)
    navigation_timeout: int = 30_000

    # Path to store persistent cookies between restarts
    cookie_storage_path: str = "data/cookies.json"

    # Pool of realistic user agents to rotate through
    user_agents: Tuple[str, ...] = field(default_factory=lambda: (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36",

        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/121.0.0.0 Safari/537.36",

        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) "
        "Gecko/20100101 Firefox/123.0",

        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36",

        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_3) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/17.2 Safari/605.1.15",
    ))


@dataclass
class SchedulerConfig:
    """Controls the long-running loop behavior."""

    # Maximum total runtime in seconds (8 hours = 28800, 10 hours = 36000)
    max_runtime: float = 36_000.0   # 10 hours

    # Rolling window size for health score calculation
    health_window_size: int = 10

    # How many consecutive failures trigger the circuit breaker
    circuit_breaker_threshold: int = 5

    # How many successful iterations needed before exiting RECOVERY → NORMAL
    recovery_ramp_steps: int = 5

    # Interval between hourly summary logs (seconds)
    summary_interval: float = 3600.0   # 1 hour


@dataclass
class AlertConfig:
    """Controls Telegram alerting behavior."""

    # Set enabled=True and fill token + chat_id to activate
    enabled:          bool  = False
    telegram_token:   str   = ""
    telegram_chat_id: str   = ""

    # Which events trigger alerts
    alert_on_circuit_breaker: bool  = True
    alert_on_health_drop:     bool  = True
    alert_on_schema_drift:    bool  = True
    alert_on_session_end:     bool  = True

    # Health threshold below which alert fires (separate from mode threshold)
    health_alert_threshold:   float = 0.3


@dataclass
class BaseConfig:
    """
    Master config object passed through the system.
    Instantiate once in main.py, pass to all modules.
    """
    delay:     DelayConfig     = field(default_factory=DelayConfig)
    retry:     RetryConfig     = field(default_factory=RetryConfig)
    browser:   BrowserConfig   = field(default_factory=BrowserConfig)
    scheduler: SchedulerConfig = field(default_factory=SchedulerConfig)
    alerts:    AlertConfig     = field(default_factory=AlertConfig)
