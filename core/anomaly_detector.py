# =============================================================================
# core/anomaly_detector.py
# Detects anomalies in scraped pages beyond keyword-based block detection.
#
# Responsibilities:
#   - HTML size deviation (page much smaller than historical average)
#   - Missing structural elements (nav, body content suddenly gone)
#   - Redirect mismatch (landed URL differs from requested URL)
#
# Returns AnomalyReport with severity: none / soft / hard
#
# Does NOT:
#   - Extract data (extractor.py)
#   - Validate data quality (response_validator.py)
#   - Make retry or mode decisions (scheduler.py)
# =============================================================================

from dataclasses import dataclass, field
from collections import deque
from typing import Deque, List, Optional
from monitoring.logger import get_logger

logger = get_logger("anomaly_detector")

# Configurable thresholds
HTML_SIZE_DROP_THRESHOLD  = 0.4   # page must be at least 40% of avg size
HTML_HISTORY_WINDOW       = 20    # keep last N page sizes for avg
REDIRECT_MISMATCH_SIGNALS = [     # URL fragments that signal a redirect trap
    "/login", "/verify", "/captcha",
    "/sorry", "/blocked", "/error",
    "/challenge", "/checkpoint",
]


@dataclass
class AnomalyReport:
    """
    Result of anomaly detection after a page load.

    severity:
        none  → everything looks normal
        soft  → something slightly off, worth noting
        hard  → clear anomaly, treat as block signal
    """
    severity:  str              # "none" | "soft" | "hard"
    signals:   List[str]        = field(default_factory=list)
    details:   str              = ""

    def is_anomalous(self) -> bool:
        return self.severity != "none"

    def is_hard(self) -> bool:
        return self.severity == "hard"


class AnomalyDetector:
    """
    Lightweight anomaly detection using 3 signals:
    1. HTML size deviation from rolling average
    2. Missing structural elements (nav, main content)
    3. Redirect mismatch (requested URL vs actual landed URL)
    """

    def __init__(self):
        self._html_size_history: Deque[int] = deque(maxlen=HTML_HISTORY_WINDOW)

    def analyze(
        self,
        page_html:    str,
        requested_url: str,
        landed_url:    str,
    ) -> AnomalyReport:
        """
        Run all anomaly checks. Returns AnomalyReport.
        Called after every page load, before extraction.
        """
        signals: List[str] = []
        severity = "none"

        html_size = len(page_html)

        # ── Check 1: HTML size deviation ─────────────────────────────────────
        size_signal = self._check_html_size(html_size)
        if size_signal:
            signals.append(size_signal)
            severity = "hard"   # tiny page = strong block signal

        # Update rolling average AFTER check (don't pollute with anomalous pages)
        if not size_signal:
            self._html_size_history.append(html_size)

        # ── Check 2: Missing structural elements ─────────────────────────────
        structure_signal = self._check_structure(page_html)
        if structure_signal:
            signals.append(structure_signal)
            if severity == "none":
                severity = "soft"

        # ── Check 3: Redirect mismatch ───────────────────────────────────────
        redirect_signal = self._check_redirect(requested_url, landed_url)
        if redirect_signal:
            signals.append(redirect_signal)
            severity = "hard"   # redirect to auth/captcha = definite block

        # Build report
        if signals:
            details = " | ".join(signals)
            logger.warning(f"Anomaly detected [{severity}]: {details}")
        else:
            logger.debug(
                f"No anomalies | html_size={html_size} | "
                f"avg={self._avg_html_size()}"
            )

        return AnomalyReport(severity=severity, signals=signals,
                             details=" | ".join(signals))

    # -------------------------------------------------------------------------
    # Internal checks
    # -------------------------------------------------------------------------

    def _check_html_size(self, current_size: int) -> Optional[str]:
        """
        Flag if page is significantly smaller than historical average.
        Indicates a block/error page served instead of real content.
        """
        if len(self._html_size_history) < 3:
            # Not enough history yet — skip check
            return None

        avg = self._avg_html_size()
        if avg == 0:
            return None

        ratio = current_size / avg
        if ratio < HTML_SIZE_DROP_THRESHOLD:
            return (
                f"html_size_drop: {current_size} bytes "
                f"vs avg {avg:.0f} ({ratio:.0%} of expected)"
            )
        return None

    def _check_structure(self, html: str) -> Optional[str]:
        """
        Check for absence of common structural elements.
        A page with no <body>, <nav>, <main>, or <header> is suspicious.
        """
        if not html:
            return "empty_html: page returned no content"

        html_lower = html.lower()
        missing = []

        # These elements should exist on virtually any real page
        structural_checks = {
            "<body":   "body",
            "<nav":    "nav",
        }

        for tag, name in structural_checks.items():
            if tag not in html_lower:
                missing.append(name)

        if len(missing) >= 2:
            return f"missing_structure: [{', '.join(missing)}] not found"

        return None

    def _check_redirect(self, requested: str, landed: str) -> Optional[str]:
        """
        Detect if we were redirected to a known block/auth page.
        """
        if not landed or not requested:
            return None

        # Normalize for comparison
        req_clean = requested.rstrip("/").lower()
        land_clean = landed.rstrip("/").lower()

        if req_clean == land_clean:
            return None

        # Check if landed URL contains known block signals
        for signal in REDIRECT_MISMATCH_SIGNALS:
            if signal in land_clean:
                return f"redirect_trap: {requested} → {landed}"

        # Generic redirect (different domain = suspicious)
        req_domain  = req_clean.split("/")[2] if "//" in req_clean else req_clean
        land_domain = land_clean.split("/")[2] if "//" in land_clean else land_clean

        if req_domain != land_domain:
            return f"domain_redirect: {req_domain} → {land_domain}"

        return None

    def _avg_html_size(self) -> float:
        if not self._html_size_history:
            return 0.0
        return sum(self._html_size_history) / len(self._html_size_history)
