# =============================================================================
# monitoring/alerter.py
# Sends Telegram notifications on critical scraper events.
#
# Responsibilities:
#   - Send alert when circuit breaker trips
#   - Send alert when health score drops critically
#   - Send alert when schema drift is detected
#   - Send session end summary
#   - Fail silently — never crash the main loop
#
# Setup (one-time):
#   1. Message @BotFather on Telegram → create bot → get token
#   2. Message your bot → get chat_id from:
#      https://api.telegram.org/bot<TOKEN>/getUpdates
#   3. Set in base_config.py:
#      alerts_enabled = True
#      telegram_token = "your_token"
#      telegram_chat_id = "your_chat_id"
#
# Does NOT:
#   - Make scraping decisions
#   - Block execution if Telegram is unreachable
# =============================================================================

import urllib.request
import urllib.parse
import json
from datetime import datetime
from typing import Optional

from constants import (
    ALERT_CIRCUIT_BREAKER, ALERT_HEALTH_DROP,
    ALERT_SCHEMA_DRIFT, ALERT_SESSION_END, ALERT_SYSTEM_ERROR,
)
from monitoring.logger import get_logger

logger = get_logger("alerter")

TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"


class Alerter:
    """
    Sends Telegram alerts on critical scraper events.
    All methods fail silently — alerts must never crash the scraper.
    """

    def __init__(
        self,
        enabled: bool = False,
        telegram_token: str = "",
        telegram_chat_id: str = "",
        target_name: str = "",
    ):
        self._enabled  = enabled
        self._token    = telegram_token
        self._chat_id  = telegram_chat_id
        self._target   = target_name

        if enabled and (not telegram_token or not telegram_chat_id):
            logger.warning(
                "Alerter enabled but token/chat_id missing — alerts disabled"
            )
            self._enabled = False

        if self._enabled:
            logger.info("Alerter initialized — Telegram notifications active")
        else:
            logger.info("Alerter initialized — notifications disabled")

    # -------------------------------------------------------------------------
    # Public alert methods
    # -------------------------------------------------------------------------

    def alert_circuit_breaker(self, consecutive_failures: int, mode: str) -> None:
        """Called when circuit breaker trips."""
        self._send(
            event=ALERT_CIRCUIT_BREAKER,
            emoji="🔴",
            title="Circuit Breaker Tripped",
            lines=[
                f"Target: {self._target}",
                f"Consecutive failures: {consecutive_failures}",
                f"Mode: {mode}",
                f"Action: entering PAUSE mode",
            ]
        )

    def alert_health_drop(self, health: float, mode: str) -> None:
        """Called when health drops below critical threshold."""
        self._send(
            event=ALERT_HEALTH_DROP,
            emoji="⚠️",
            title="Health Score Critical",
            lines=[
                f"Target: {self._target}",
                f"Health score: {health:.2f}",
                f"Mode: {mode}",
                f"Action: system slowing down",
            ]
        )

    def alert_schema_drift(self, drift_fields: list) -> None:
        """Called when quality tracker detects drift."""
        field_lines = [
            f"  • {f['field']}: {f['previous_rate']:.0%} → {f['current_rate']:.0%}"
            for f in drift_fields
        ]
        self._send(
            event=ALERT_SCHEMA_DRIFT,
            emoji="📉",
            title="Schema Drift Detected",
            lines=[
                f"Target: {self._target}",
                f"Affected fields: {len(drift_fields)}",
            ] + field_lines + [
                "Action: check target selectors",
            ]
        )

    def alert_session_end(self, metrics: dict) -> None:
        """Called at session end with summary metrics."""
        self._send(
            event=ALERT_SESSION_END,
            emoji="✅",
            title="Session Complete",
            lines=[
                f"Target: {self._target}",
                f"Runtime: {metrics.get('runtime_hours', 0):.2f}h",
                f"Iterations: {metrics.get('total_iterations', 0)}",
                f"Success rate: {metrics.get('success_rate', 0):.0%}",
                f"Avg health: {metrics.get('avg_health_score', 0):.2f}",
                f"Final mode: {metrics.get('final_mode', 'N/A')}",
            ]
        )

    def alert_system_error(self, error: str) -> None:
        """Called when an unexpected system error occurs."""
        self._send(
            event=ALERT_SYSTEM_ERROR,
            emoji="💥",
            title="System Error",
            lines=[
                f"Target: {self._target}",
                f"Error: {error[:200]}",
                "Action: check logs/errors.log",
            ]
        )

    def test_connection(self) -> bool:
        """
        Send a test message to verify Telegram setup.
        Returns True if successful.
        Call manually: alerter.test_connection()
        """
        return self._send(
            event="test",
            emoji="🧪",
            title="Alerter Test",
            lines=[
                f"Target: {self._target}",
                "Connection successful",
                f"Time: {datetime.now().strftime('%H:%M:%S')}",
            ]
        )

    # -------------------------------------------------------------------------
    # Internal
    # -------------------------------------------------------------------------

    def _send(
        self,
        event: str,
        emoji: str,
        title: str,
        lines: list,
    ) -> bool:
        """
        Build and send a Telegram message.
        Returns True on success, False on any failure.
        Never raises — always fails silently.
        """
        if not self._enabled:
            # Log locally even when Telegram is disabled
            logger.info(
                f"[ALERT:{event}] {title} | " + " | ".join(lines)
            )
            return False

        try:
            text = self._format_message(emoji, title, lines)
            url  = TELEGRAM_API.format(token=self._token)
            data = urllib.parse.urlencode({
                "chat_id":    self._chat_id,
                "text":       text,
                "parse_mode": "HTML",
            }).encode("utf-8")

            req = urllib.request.Request(url, data=data, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:
                result = json.loads(resp.read())
                if result.get("ok"):
                    logger.info(f"Alert sent: {event}")
                    return True
                else:
                    logger.warning(f"Telegram rejected alert: {result}")
                    return False

        except Exception as e:
            # Never crash the scraper due to alert failure
            logger.warning(f"Alert failed (non-critical): {event} — {e}")
            return False

    @staticmethod
    def _format_message(emoji: str, title: str, lines: list) -> str:
        """Format a clean Telegram HTML message."""
        header = f"{emoji} <b>{title}</b>"
        body   = "\n".join(f"  {line}" for line in lines)
        footer = f"\n🕐 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        return f"{header}\n\n{body}{footer}"
