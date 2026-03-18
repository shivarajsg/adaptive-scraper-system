# =============================================================================
# targets/legalseva.py
# Simple config-based target for https://legalseva.co.in
# Updated: selectors now use fallback lists where appropriate.
# =============================================================================

from typing import Dict, List, Union
from targets.base_target import BaseTarget, ValidationRules


class LegalSevaTarget(BaseTarget):

    @property
    def name(self) -> str:
        return "legalseva"

    @property
    def urls(self) -> List[str]:
        return [
            "https://legalseva.co.in/",
            "https://legalseva.co.in/services",
            "https://legalseva.co.in/vision",
            "https://legalseva.co.in/contact",
        ]

    @property
    def selectors(self) -> Dict[str, Union[str, List[str]]]:
        return {
            # Fallback: try h1 first, then h2, h3, then page <title>
            "page_title":     ["h1", "h2", "h3", "title"],

            # Headings
            "headings":       "h3",

            # Service sections
            "service_titles": "h6",

            # Body content
            "content":        "p",

            # Navigation
            "nav_links":      "nav a",

            # Contact — fallback between formats
            "contact_phone":  ["a[href^='tel']", ".phone", "[class*='phone']"],
            "contact_email":  ["a[href^='mailto']", ".email", "[class*='email']"],
        }

    @property
    def validation_rules(self) -> ValidationRules:
        return ValidationRules(
            min_fields_extracted=2,
            required_fields=["page_title"],
            title_not_contains=["test", "dummy", "undefined"],
            block_page_keywords=[
                "access denied", "403", "captcha",
                "please verify", "blocked"
            ],
        )

    @property
    def extra_delay(self) -> float:
        return 0.0
