# =============================================================================
# constants.py
# Centralized constants for the entire scraper system.
# All status strings, mode names, and fixed labels live here.
# No logic. No imports. Just values.
# =============================================================================

# --- ScrapeResult Status Values ---
STATUS_SUCCESS = "success"
STATUS_PARTIAL = "partial"
STATUS_FAILURE = "failure"
STATUS_BLOCK   = "block"

# --- Scheduler Modes (State Machine) ---
MODE_NORMAL   = "NORMAL"
MODE_SLOW     = "SLOW"
MODE_PAUSE    = "PAUSE"
MODE_RECOVERY = "RECOVERY"

# --- Health Score Weights ---
HEALTH_WEIGHT_SUCCESS = 1.0
HEALTH_WEIGHT_PARTIAL = 0.5
HEALTH_WEIGHT_FAILURE = -1.0
HEALTH_WEIGHT_BLOCK   = -2.0

# --- Health Thresholds (used by scheduler to transition modes) ---
HEALTH_THRESHOLD_NORMAL   = 0.7   # above this → NORMAL
HEALTH_THRESHOLD_SLOW     = 0.4   # between 0.4–0.7 → SLOW
HEALTH_THRESHOLD_PAUSE    = 0.0   # below 0.4 → PAUSE

# --- Circuit Breaker ---
CIRCUIT_BREAKER_THRESHOLD = 5     # consecutive failures before global pause

# --- Storage Backends ---
STORAGE_SQLITE = "sqlite"
STORAGE_CSV    = "csv"
STORAGE_JSON   = "json"

# --- Log Event Types ---
LOG_ITERATION = "ITERATION"
LOG_RETRY     = "RETRY"
LOG_BROWSER   = "BROWSER"
LOG_SUMMARY   = "SUMMARY"
LOG_ERROR     = "ERROR"

# --- Failure Classification Types ---
# Stored per-iteration in SQLite for pattern analysis
BLOCK_CAPTCHA    = "captcha"
BLOCK_RATE_LIMIT = "rate_limit"
BLOCK_REDIRECT   = "redirect"
BLOCK_EMPTY_PAGE = "empty_page"
BLOCK_UNKNOWN    = "unknown_block"

# --- Anomaly Severity Levels ---
ANOMALY_NONE = "none"
ANOMALY_SOFT = "soft"   # slow down
ANOMALY_HARD = "hard"   # pause immediately

# --- Data Quality / Drift Detection ---
SCHEMA_DRIFT_THRESHOLD = 0.2    # alert if field rate drops by 20%
MIN_SESSIONS_FOR_DRIFT = 2      # need at least 2 sessions to compare

# --- Alerter Event Types ---
ALERT_CIRCUIT_BREAKER = "circuit_breaker_tripped"
ALERT_HEALTH_DROP     = "health_score_critical"
ALERT_SCHEMA_DRIFT    = "schema_drift_detected"
ALERT_SESSION_END     = "session_ended"
ALERT_SYSTEM_ERROR    = "system_error"
