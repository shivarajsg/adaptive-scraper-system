# =============================================================================
# core/extractor.py
# Extracts structured data from a loaded Playwright page.
#
# Responsibilities:
#   - Use CSS selectors from target config to extract data
#   - Support fallback selectors: try each in order, first match wins
#   - Return raw extracted data as a dict
#   - Return page HTML for validation
#
# Selector format (both supported):
#   Single  : "h1"
#   Fallback: ["h1", "h2", ".title", "title"]
#
# Does NOT:
#   - Judge whether data is valid (that's response_validator)
#   - Make retry decisions
#   - Handle browser or network errors
# =============================================================================

from typing import Any, Dict, List, Tuple, Union
from playwright.async_api import Page
from monitoring.logger import get_logger, log_error

logger = get_logger("extractor")


class Extractor:
    """
    Extracts data from a loaded page using CSS selectors.
    Supports both single selectors and fallback selector lists.
    """

    async def extract(
        self, page: Page, selectors: Dict[str, Union[str, List[str]]]
    ) -> Tuple[Dict[str, Any], str]:
        """
        Extract data using all provided selectors.

        Supports:
            "field": "h1"                      -> single selector
            "field": ["h1", "h2", ".title"]    -> fallback list

        For fallback lists: tries each selector in order.
        First one that returns data wins.

        Returns:
            (data_dict, page_html)
        """
        data: Dict[str, Any] = {}

        for field_name, selector in selectors.items():
            try:
                value, matched = await self._extract_with_fallback(
                    page, field_name, selector
                )
                if value is not None:
                    data[field_name] = value
                    if isinstance(selector, list):
                        logger.debug(
                            f"Field '{field_name}' matched via "
                            f"fallback selector: '{matched}'"
                        )
            except Exception as e:
                log_error(logger, e, f"extract_field:{field_name}")
                data[field_name] = None

        try:
            page_html = await page.content()
        except Exception as e:
            log_error(logger, e, "get_page_content")
            page_html = ""

        extracted_count = len([v for v in data.values() if v])
        logger.debug(f"Extracted {extracted_count} / {len(selectors)} fields")

        return data, page_html

    async def _extract_with_fallback(
        self,
        page: Page,
        field_name: str,
        selector: Union[str, List[str]],
    ) -> Tuple[Any, str]:
        """
        Try selector or list of selectors in order.
        Returns (value, matched_selector). Value is None if nothing found.
        """
        selector_list = [selector] if isinstance(selector, str) else selector

        for sel in selector_list:
            value = await self._extract_field(page, sel)
            if value is not None and value != "" and value != []:
                return value, sel

        if len(selector_list) > 1:
            logger.debug(
                f"Field '{field_name}': all {len(selector_list)} "
                f"fallback selectors returned empty"
            )
        return None, ""

    async def _extract_field(self, page: Page, selector: str) -> Any:
        """Extract a single field using one selector."""
        elements = await page.query_selector_all(selector)

        if not elements:
            return None

        if len(elements) == 1:
            return await self._get_text(elements[0])
        else:
            texts: List[str] = []
            for el in elements:
                text = await self._get_text(el)
                if text:
                    texts.append(text)
            return texts if texts else None

    @staticmethod
    async def _get_text(element) -> str:
        """Get clean text from an element."""
        try:
            text = await element.inner_text()
            return text.strip() if text else ""
        except Exception:
            return ""
