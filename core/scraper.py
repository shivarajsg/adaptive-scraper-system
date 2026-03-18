# =============================================================================
# core/scraper.py
# Generic browser interaction engine.
#
# Responsibilities:
#   - Visit a URL using the browser
#   - Perform human-like actions (scroll, hover, wait)
#   - Return raw page content for extractor
#   - Measure response time
#
# Does NOT:
#   - Retry on failure (that's error_handler)
#   - Validate data (that's response_validator)
#   - Extract structured data (that's extractor)
#   - Make state decisions (that's scheduler)
# =============================================================================

import asyncio
import random
import time
from typing import Tuple

from playwright.async_api import Page, TimeoutError as PlaywrightTimeout

from config.base_config import BrowserConfig
from core.browser_manager import BrowserManager
from monitoring.logger import get_logger, log_error

logger = get_logger("scraper")


class Scraper:
    """
    Handles the mechanical act of visiting a URL with human-like behavior.
    Returns (page_object, response_time_seconds, page_html).
    """

    def __init__(self, browser_manager: BrowserManager, browser_config: BrowserConfig):
        self._browser_manager = browser_manager
        self._config = browser_config

    async def visit(self, url: str, extra_delay: float = 0.0) -> Tuple[Page, float, str]:
        """
        Visit a URL and return (page, response_time, html).

        Performs:
        - Navigate to URL
        - Wait for DOM content loaded
        - Simulate human scroll behavior
        - Apply extra delay for sensitive targets
        - Return page object + timing + HTML

        Raises:
            PlaywrightTimeout : page took too long to load
            Exception         : any other browser error
        """
        page = await self._browser_manager.get_page()
        start_time = time.time()

        try:
            # Navigate with smart wait strategy
            await page.goto(url, wait_until="domcontentloaded",
                            timeout=self._config.navigation_timeout)

            # Wait for page to settle (extra JS render time)
            await asyncio.sleep(random.uniform(0.8, 1.5))

            # Human-like scroll behavior
            await self._simulate_human_scroll(page)

            # Optional extra delay for target-specific sensitivity
            if extra_delay > 0:
                await asyncio.sleep(extra_delay)

            response_time = time.time() - start_time

            # Get page HTML
            html = await page.content()

            logger.debug(f"Visited {url} in {response_time:.2f}s")
            return page, response_time, html

        except PlaywrightTimeout as e:
            response_time = time.time() - start_time
            await self._browser_manager.close_page(page)
            raise PlaywrightTimeout(
                f"Timeout after {response_time:.1f}s visiting {url}"
            ) from e

        except Exception as e:
            response_time = time.time() - start_time
            await self._browser_manager.close_page(page)
            log_error(logger, e, f"visit:{url}")
            raise

    # -------------------------------------------------------------------------
    # Human-like behavior
    # -------------------------------------------------------------------------

    async def _simulate_human_scroll(self, page: Page) -> None:
        """
        Simulate realistic human scrolling:
        - 2-4 scroll steps downward
        - Random pause between each scroll
        - Occasionally scroll back up slightly
        """
        try:
            viewport_height = 768  # matches browser_manager viewport config

            # Get total page height
            total_height = await page.evaluate("document.body.scrollHeight")

            if total_height <= viewport_height:
                # Short page — just a small scroll and return
                await page.evaluate(f"window.scrollBy(0, {random.randint(50, 150)})")
                await asyncio.sleep(random.uniform(0.3, 0.7))
                return

            scroll_steps = random.randint(2, 4)
            step_size = min(total_height // scroll_steps, 600)

            for i in range(scroll_steps):
                # Scroll down by step
                scroll_amount = step_size + random.randint(-50, 50)
                await page.evaluate(f"window.scrollBy(0, {scroll_amount})")
                await asyncio.sleep(random.uniform(0.4, 1.2))

                # Occasionally pause longer (human reads content)
                if random.random() < 0.3:
                    await asyncio.sleep(random.uniform(0.5, 1.5))

            # Occasionally scroll back up a little (human-like)
            if random.random() < 0.4:
                await page.evaluate(f"window.scrollBy(0, -{random.randint(100, 300)})")
                await asyncio.sleep(random.uniform(0.3, 0.8))

        except Exception:
            # Scroll is non-critical — don't let it break the visit
            pass
