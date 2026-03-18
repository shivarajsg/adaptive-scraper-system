# =============================================================================
# targets/base_target.py
# Abstract base class that every target (simple or complex) must inherit from.
#
# Simple targets (like LegalSeva) → just fill in the config fields
# Complex targets (like Amazon)   → override execute() with custom logic
# =============================================================================

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ValidationRules:
    """
    Per-target data validation rules.
    Used by response_validator to detect silent poisoning.
    """
    # Minimum number of fields that must be extracted
    min_fields_extracted: int = 1

    # Fields that MUST be present in extracted data
    required_fields: List[str] = field(default_factory=list)

    # Field values that indicate fake/dummy data (silent poisoning signals)
    title_not_contains: List[str] = field(default_factory=lambda: [
        "test", "dummy", "undefined", "null", "n/a"
    ])

    # Minimum value for any numeric field (e.g. price)
    min_numeric_value: Optional[float] = None

    # Keywords in page HTML that indicate a block page
    block_page_keywords: List[str] = field(default_factory=lambda: [
        "access denied", "403 forbidden", "captcha",
        "please verify", "blocked", "unusual traffic",
        "cloudflare", "rate limit", "too many requests"
    ])


class BaseTarget(ABC):
    """
    Abstract base class for all scrape targets.

    Every target must define:
        name            : unique identifier
        urls            : list of URLs to scrape
        selectors       : CSS selectors for data extraction
        validation_rules: per-target validation config

    Complex targets may override:
        pre_scrape()    : actions before page loads (login, setup)
        post_scrape()   : actions after page loads (pagination, interaction)
        validate_data() : custom data validation beyond the rules
    """

    # --- Required fields (filled in by subclasses) ---

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique target identifier e.g. 'legalseva', 'amazon'"""
        ...

    @property
    @abstractmethod
    def urls(self) -> List[str]:
        """List of URLs to scrape in each cycle."""
        ...

    @property
    @abstractmethod
    def selectors(self) -> Dict[str, str]:
        """
        CSS selectors for data extraction.
        Format: { "field_name": "css_selector" }
        Example: { "title": "h1.page-title", "price": "span.price" }
        """
        ...

    @property
    def validation_rules(self) -> ValidationRules:
        """Override to provide target-specific validation rules."""
        return ValidationRules()

    @property
    def requires_login(self) -> bool:
        """Override and return True for sites that need authentication."""
        return False

    @property
    def extra_delay(self) -> float:
        """
        Extra per-target delay added on top of global config.
        For known aggressive/protected sites.
        """
        return 0.0

    # --- Optional hooks for complex targets ---

    async def pre_scrape(self, page: Any) -> None:
        """
        Called BEFORE the page is loaded.
        Override for login, cookie injection, etc.
        """
        pass

    async def post_scrape(self, page: Any) -> Dict[str, Any]:
        """
        Called AFTER the page is loaded.
        Override for pagination, JS interaction, infinite scroll, etc.
        Returns additional data to merge with selector-extracted data.
        """
        return {}

    def validate_data(self, data: Dict[str, Any]) -> bool:
        """
        Custom validation beyond ValidationRules.
        Override for target-specific business rules.
        Returns True if data is valid.
        """
        return True

    def __repr__(self) -> str:
        return f"<Target: {self.name} | URLs: {len(self.urls)}>"
