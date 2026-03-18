# =============================================================================
# core/response_validator.py
# Judges whether scraped data is real, blocked, or silently poisoned.
#
# Responsibilities:
#   - Check page HTML for block/CAPTCHA keywords
#   - Check extracted data meets validation rules
#   - Detect silent poisoning (data present but fake/garbage)
#   - Return a status string: success / partial / block / failure
#
# Does NOT:
#   - Extract data (that's extractor.py)
#   - Make retry decisions (that's error_handler.py)
#   - Control browser (that's browser_manager.py)
# =============================================================================

from typing import Any, Dict
from constants import STATUS_SUCCESS, STATUS_PARTIAL, STATUS_FAILURE, STATUS_BLOCK
from targets.base_target import ValidationRules
from monitoring.logger import get_logger

logger = get_logger("response_validator")


class ResponseValidator:
    """
    Validates extracted data quality after every scrape.
    Asks: "Did I actually get valid data, or a dressed-up failure?"
    """

    def validate(
        self,
        data: Dict[str, Any],
        page_html: str,
        rules: ValidationRules,
    ) -> str:
        """
        Run all validation checks and return a status string.

        Check order (most critical first):
        1. Block page detection      → STATUS_BLOCK
        2. Empty data check          → STATUS_FAILURE
        3. Required fields check     → STATUS_PARTIAL
        4. Silent poisoning check    → STATUS_PARTIAL
        5. Custom numeric check      → STATUS_PARTIAL
        6. All checks pass           → STATUS_SUCCESS
        """

        # 1. Block page detection — check HTML for known block keywords
        if self._is_block_page(page_html, rules):
            logger.warning("Block page detected — HTML contains block keywords")
            return STATUS_BLOCK

        # 2. Empty data — nothing extracted at all
        non_empty = {k: v for k, v in data.items() if v is not None and v != "" and v != []}
        if not non_empty:
            logger.warning("Empty data — no fields extracted")
            return STATUS_FAILURE

        # 3. Required fields missing
        for field in rules.required_fields:
            if field not in non_empty:
                logger.warning(f"Required field missing: {field}")
                return STATUS_PARTIAL

        # 4. Minimum fields threshold
        if len(non_empty) < rules.min_fields_extracted:
            logger.warning(
                f"Too few fields: got {len(non_empty)}, "
                f"need {rules.min_fields_extracted}"
            )
            return STATUS_PARTIAL

        # 5. Silent poisoning — check for dummy/fake content
        if self._is_poisoned(data, rules):
            logger.warning("Silent poisoning detected — data contains dummy values")
            return STATUS_PARTIAL

        # 6. Numeric value sanity check
        if rules.min_numeric_value is not None:
            if self._fails_numeric_check(data, rules.min_numeric_value):
                logger.warning("Numeric value below minimum threshold")
                return STATUS_PARTIAL

        logger.debug(f"Validation passed — {len(non_empty)} fields extracted")
        return STATUS_SUCCESS

    # -------------------------------------------------------------------------
    # Internal checks
    # -------------------------------------------------------------------------

    @staticmethod
    def _is_block_page(html: str, rules: ValidationRules) -> bool:
        """Check if page HTML contains any known block page keywords."""
        if not html:
            return False
        html_lower = html.lower()
        return any(keyword.lower() in html_lower for keyword in rules.block_page_keywords)

    @staticmethod
    def _is_poisoned(data: Dict[str, Any], rules: ValidationRules) -> bool:
        """
        Detect silent poisoning — data was returned but contains
        dummy/placeholder values that real pages wouldn't have.
        """
        poison_words = [w.lower() for w in rules.title_not_contains]

        for value in data.values():
            if value is None:
                continue
            # Check string values
            if isinstance(value, str):
                if value.lower() in poison_words:
                    return True
            # Check list of strings
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, str) and item.lower() in poison_words:
                        return True
        return False

    @staticmethod
    def _fails_numeric_check(data: Dict[str, Any], min_val: float) -> bool:
        """Check if any numeric-looking field is below the minimum value."""
        for value in data.values():
            if isinstance(value, (int, float)):
                if value < min_val:
                    return True
            elif isinstance(value, str):
                # Try parsing strings that look like numbers
                cleaned = value.replace(",", "").replace("$", "").replace("₹", "").strip()
                try:
                    if float(cleaned) < min_val:
                        return True
                except (ValueError, AttributeError):
                    pass
        return False
