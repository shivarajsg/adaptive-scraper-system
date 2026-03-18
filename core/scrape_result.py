# =============================================================================
# core/scrape_result.py
# The data contract passed between scraper → error_handler → scheduler → storage.
#
# Every module speaks this same language.
# No strings like "success" scattered around — use constants.
# =============================================================================

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional
from constants import STATUS_FAILURE


@dataclass
class ScrapeResult:
    """
    Structured result returned after every scrape attempt.

    status       : one of STATUS_SUCCESS / STATUS_PARTIAL / STATUS_FAILURE / STATUS_BLOCK
    data         : extracted data as a dict (empty if failure/block)
    error        : error message string if something went wrong, else None
    response_time: how long the page took to load (seconds)
    url          : the URL that was scraped
    timestamp    : when the scrape happened
    iteration    : which iteration number this was
    target_name  : which target config produced this result
    mode         : scheduler mode at time of scrape (NORMAL/SLOW/PAUSE/RECOVERY)
    health_score : rolling health score at time of scrape
    """

    status:        str
    url:           str
    iteration:     int
    target_name:   str

    data:          Dict[str, Any]   = field(default_factory=dict)
    error:         Optional[str]    = None
    response_time: float            = 0.0
    timestamp:     datetime         = field(default_factory=datetime.now)
    mode:          str              = "NORMAL"
    health_score:  float            = 1.0

    def is_success(self) -> bool:
        from constants import STATUS_SUCCESS
        return self.status == STATUS_SUCCESS

    def is_blocked(self) -> bool:
        from constants import STATUS_BLOCK
        return self.status == STATUS_BLOCK

    def is_failure(self) -> bool:
        from constants import STATUS_FAILURE
        return self.status == STATUS_FAILURE

    def is_partial(self) -> bool:
        from constants import STATUS_PARTIAL
        return self.status == STATUS_PARTIAL

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to flat dict for storage."""
        return {
            "status":        self.status,
            "url":           self.url,
            "iteration":     self.iteration,
            "target_name":   self.target_name,
            "data":          str(self.data),
            "error":         self.error or "",
            "response_time": round(self.response_time, 3),
            "timestamp":     self.timestamp.isoformat(),
            "mode":          self.mode,
            "health_score":  round(self.health_score, 3),
        }

    @staticmethod
    def make_failure(url: str, iteration: int, target_name: str,
                     error: str, response_time: float = 0.0) -> "ScrapeResult":
        """Convenience constructor for failure results."""
        return ScrapeResult(
            status=STATUS_FAILURE,
            url=url,
            iteration=iteration,
            target_name=target_name,
            error=error,
            response_time=response_time,
        )
