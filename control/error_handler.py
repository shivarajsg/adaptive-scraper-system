# =============================================================================
# control/error_handler.py
# Execution resilience layer.
#
# Responsibilities:
#   - Run the scraper with retry logic
#   - Exponential backoff with jitter between attempts
#   - Classify failures (timeout / block / network / unknown)
#   - Return a final ScrapeResult to the scheduler
#
# Does NOT:
#   - Decide what to do after the result (that's scheduler)
#   - Extract or validate data (that's extractor / validator)
#   - Control browser restarts (that's browser_manager)
# =============================================================================

import asyncio
import random
import time
from typing import Optional

from playwright.async_api import TimeoutError as PlaywrightTimeout

from config.base_config import RetryConfig
from constants import STATUS_FAILURE, STATUS_BLOCK
from core.browser_manager import BrowserManager
from core.extractor import Extractor
from core.response_validator import ResponseValidator
from core.scrape_result import ScrapeResult
from core.scraper import Scraper
from monitoring.logger import get_logger, log_retry, log_error
from targets.base_target import BaseTarget

logger = get_logger("error_handler")


# ---------------------------------------------------------------------------
# Failure classification
# ---------------------------------------------------------------------------

def classify_error(error: Exception) -> str:
    """
    Map an exception to a human-readable failure reason.
    Used in logs and for deciding retry behavior.
    """
    error_str = str(error).lower()

    if isinstance(error, PlaywrightTimeout):
        return "timeout"
    if "net::" in error_str or "connection" in error_str or "network" in error_str:
        return "network_error"
    if "403" in error_str or "429" in error_str:
        return "http_block"
    if "captcha" in error_str or "blocked" in error_str:
        return "captcha_block"
    if "target closed" in error_str or "browser" in error_str:
        return "browser_crash"
    return "unknown_error"


def compute_backoff(attempt: int, config: RetryConfig) -> float:
    """
    Exponential backoff with jitter.
    Formula: min(base_wait * 2^attempt + jitter, max_wait)
    """
    base = config.base_wait * (2 ** attempt)
    jitter = random.uniform(0, config.jitter_max)
    return min(base + jitter, config.max_wait)


# ---------------------------------------------------------------------------
# Error Handler
# ---------------------------------------------------------------------------

class ErrorHandler:
    """
    Wraps the scraper with retry logic and returns a final ScrapeResult.
    The scheduler calls this — never calls the scraper directly.
    """

    def __init__(
        self,
        scraper: Scraper,
        extractor: Extractor,
        validator: ResponseValidator,
        browser_manager: BrowserManager,
        retry_config: RetryConfig,
    ):
        self._scraper        = scraper
        self._extractor      = extractor
        self._validator      = validator
        self._browser_manager = browser_manager
        self._config         = retry_config

    async def execute(
        self,
        url: str,
        target: BaseTarget,
        iteration: int,
    ) -> ScrapeResult:
        """
        Execute a full scrape cycle with retry logic.

        Flow:
          attempt 1 → scrape → validate → return if success
          attempt 2 → backoff → scrape → validate → return if success
          attempt N → final failure result returned to scheduler
        """
        last_error: Optional[Exception] = None

        for attempt in range(self._config.max_attempts):

            try:
                result = await self._single_attempt(url, target, iteration, attempt)

                # Don't retry on block — return immediately so scheduler
                # can enter PAUSE mode without wasting more attempts
                if result.is_blocked():
                    logger.warning(f"Block detected on attempt {attempt + 1} — returning to scheduler")
                    return result

                # Success or partial — return to scheduler
                if result.is_success() or result.is_partial():
                    return result

                # Failure — log and retry
                reason = result.error or "unknown"
                wait = compute_backoff(attempt, self._config)
                log_retry(logger, attempt + 1, self._config.max_attempts, wait, reason)
                await asyncio.sleep(wait)

            except Exception as e:
                last_error = e
                reason = classify_error(e)
                log_error(logger, e, f"attempt {attempt + 1}/{self._config.max_attempts}")

                if attempt < self._config.max_attempts - 1:
                    wait = compute_backoff(attempt, self._config)
                    log_retry(logger, attempt + 1, self._config.max_attempts, wait, reason)
                    await asyncio.sleep(wait)

        # All attempts exhausted
        error_msg = str(last_error) if last_error else "all retry attempts exhausted"
        logger.error(f"All {self._config.max_attempts} attempts failed for {url}")
        return ScrapeResult.make_failure(
            url=url,
            iteration=iteration,
            target_name=target.name,
            error=error_msg,
        )

    # -------------------------------------------------------------------------
    # Single attempt
    # -------------------------------------------------------------------------

    async def _single_attempt(
        self,
        url: str,
        target: BaseTarget,
        iteration: int,
        attempt: int,
    ) -> ScrapeResult:
        """
        One complete scrape attempt:
        visit → pre_scrape hook → extract → post_scrape hook → validate
        """
        page = None

        try:
            # 1. Visit the page
            page, response_time, html = await self._scraper.visit(
                url, extra_delay=target.extra_delay
            )

            # 2. Run pre_scrape hook (login, setup — mostly no-op for simple targets)
            await target.pre_scrape(page)

            # 3. Extract data using target selectors
            data, page_html = await self._extractor.extract(page, target.selectors)

            # 4. Run post_scrape hook (pagination, JS interaction — complex targets)
            extra_data = await target.post_scrape(page)
            if extra_data:
                data.update(extra_data)

            # 5. Validate extracted data
            status = self._validator.validate(data, page_html, target.validation_rules)

            return ScrapeResult(
                status=status,
                url=url,
                iteration=iteration,
                target_name=target.name,
                data=data if status != STATUS_BLOCK else {},
                response_time=response_time,
            )

        finally:
            # Always close the page — memory management
            if page is not None:
                await self._browser_manager.close_page(page)
