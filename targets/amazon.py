# =============================================================================
# targets/amazon.py
# Complex class-based target for Amazon product search results.
#
# Overrides post_scrape() for pagination + scroll interaction.
# Demonstrates how complex targets extend the base.
#
# NOTE: Amazon has strong bot protection.
# This target is provided as a structural example.
# Actual extraction success depends on environment and is not guaranteed.
# =============================================================================

import asyncio
import random
from typing import Any, Dict, List
from targets.base_target import BaseTarget, ValidationRules


class AmazonTarget(BaseTarget):
    """
    Complex target for Amazon product search.
    Demonstrates: pagination, custom validation, extra delays.
    """

    # Search query to scrape — change as needed
    SEARCH_QUERY = "python programming books"

    @property
    def name(self) -> str:
        return "amazon"

    @property
    def urls(self) -> List[str]:
        query = self.SEARCH_QUERY.replace(" ", "+")
        return [
            f"https://www.amazon.in/s?k={query}&page=1",
            f"https://www.amazon.in/s?k={query}&page=2",
        ]

    @property
    def selectors(self) -> Dict[str, str]:
        return {
            "product_title":  "span.a-text-normal",
            "product_price":  "span.a-price-whole",
            "product_rating": "span.a-icon-alt",
            "product_link":   "a.a-link-normal.s-no-outline",
        }

    @property
    def validation_rules(self) -> ValidationRules:
        return ValidationRules(
            min_fields_extracted=3,
            required_fields=["product_title"],
            title_not_contains=["test", "dummy"],
            block_page_keywords=[
                "sorry, we just need to make sure",
                "enter the characters you see below",
                "robot", "captcha", "blocked",
                "access denied"
            ],
            min_numeric_value=1.0,
        )

    @property
    def extra_delay(self) -> float:
        # Amazon is aggressive — add extra 3-5 sec on top of global delay
        return random.uniform(3.0, 5.0)

    async def post_scrape(self, page: Any) -> Dict[str, Any]:
        """
        After main page load:
        - Scroll through results slowly (human-like)
        - Capture additional product count info
        """
        extra_data = {}

        try:
            # Scroll through page slowly
            for _ in range(3):
                await page.evaluate("window.scrollBy(0, 400)")
                await asyncio.sleep(random.uniform(0.8, 1.5))

            # Try to get total result count
            result_count_el = await page.query_selector(
                "span.a-color-state.a-text-bold"
            )
            if result_count_el:
                extra_data["result_count"] = await result_count_el.inner_text()

        except Exception:
            pass   # post_scrape extras are non-critical

        return extra_data

    def validate_data(self, data: Dict[str, Any]) -> bool:
        """Amazon-specific: must have at least one product title."""
        titles = data.get("product_title", [])
        if isinstance(titles, list):
            return len(titles) > 0
        return bool(titles)
