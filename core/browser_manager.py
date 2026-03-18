# =============================================================================
# core/browser_manager.py
# Manages the entire browser lifecycle.
#
# Responsibilities:
#   - Launch Playwright browser with stealth settings
#   - Rotate user agents from a realistic pool
#   - Persist and restore cookies between restarts
#   - Restart browser between iterations (never mid-scrape)
#   - Log all browser lifecycle events
#
# Does NOT:
#   - Contain scraping logic
#   - Make retry decisions
#   - Touch extracted data
# =============================================================================

import asyncio
import json
import random
import time
from pathlib import Path
from typing import Optional

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    Playwright,
)

from config.base_config import BrowserConfig
from monitoring.logger import get_logger, log_browser_event, log_error

logger = get_logger("browser_manager")


class BrowserManager:
    """
    Manages the Playwright browser instance for the full scraping session.

    Key behaviors:
    - Applies stealth patches to hide automation signals
    - Rotates user agents to avoid fingerprint consistency
    - Saves and restores cookies on every restart
    - Tracks time since last restart for scheduled restarts
    - Restart happens ONLY between iterations (never mid-scrape)
    """

    # Realistic viewport pool — rotated on every browser restart
    VIEWPORT_POOL = [
        {"width": 1366, "height": 768},
        {"width": 1440, "height": 900},
        {"width": 1920, "height": 1080},
        {"width": 1536, "height": 864},
        {"width": 1280, "height": 800},
    ]

    def __init__(self, config: BrowserConfig):
        self._config          = config
        self._playwright: Optional[Playwright]     = None
        self._browser:    Optional[Browser]        = None
        self._context:    Optional[BrowserContext] = None
        self._last_restart_time: float             = 0.0
        self._current_user_agent: str              = ""
        self._current_viewport: dict               = self.VIEWPORT_POOL[0]

        # Ensure cookie storage directory exists
        Path(config.cookie_storage_path).parent.mkdir(parents=True, exist_ok=True)

    # -------------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------------

    async def start(self) -> None:
        """Launch the browser for the first time."""
        await self._launch_browser()
        self._last_restart_time = time.time()
        log_browser_event(logger, "start", f"headless={self._config.headless}")

    async def stop(self) -> None:
        """Gracefully shut down browser and save cookies."""
        await self._save_cookies()
        await self._close_browser()
        log_browser_event(logger, "stop", "session ended cleanly")

    async def get_page(self) -> Page:
        """
        Returns a fresh page from the current browser context.
        Called by scraper before each URL visit.
        """
        if self._context is None:
            raise RuntimeError("Browser not started. Call start() first.")
        page = await self._context.new_page()
        page.set_default_navigation_timeout(self._config.navigation_timeout)
        return page

    async def close_page(self, page: Page) -> None:
        """Close a page after use to free memory."""
        try:
            await page.close()
        except Exception:
            pass

    def should_restart(self) -> bool:
        """
        Returns True if enough time has passed for a scheduled restart.
        Called by scheduler between iterations — never during a scrape.
        """
        elapsed = time.time() - self._last_restart_time
        return elapsed >= self._config.restart_interval

    async def restart(self) -> None:
        """
        Perform a controlled browser restart between iterations.
        Saves cookies first, then relaunches with a new user agent.
        """
        log_browser_event(logger, "restart_begin", "saving session before restart")
        await self._save_cookies()
        await self._close_browser()
        await asyncio.sleep(random.uniform(2.0, 5.0))  # brief pause before relaunch
        await self._launch_browser()
        self._last_restart_time = time.time()
        log_browser_event(logger, "restart_complete", f"new_ua={self._current_user_agent[:50]}...")

    # -------------------------------------------------------------------------
    # Internal: Launch & Close
    # -------------------------------------------------------------------------

    async def _launch_browser(self) -> None:
        """Launch Playwright, apply stealth settings, restore cookies."""
        self._playwright = await async_playwright().start()

        self._current_user_agent = random.choice(self._config.user_agents)
        self._current_viewport = random.choice(self.VIEWPORT_POOL)

        self._browser = await getattr(
            self._playwright, self._config.browser_type
        ).launch(
            headless=self._config.headless,
            timeout=self._config.launch_timeout,
            args=[
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
                "--disable-infobars",
                "--disable-extensions",
                "--disable-gpu",
                "--disable-dev-shm-usage",
            ],
        )

        self._context = await self._browser.new_context(
            user_agent=self._current_user_agent,
            viewport=self._current_viewport,
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            java_script_enabled=True,
        )

        # Apply stealth patches via JavaScript injection
        await self._apply_stealth_patches()

        # Restore saved cookies from previous session
        await self._load_cookies()

    async def _close_browser(self) -> None:
        """Close context, browser, and playwright cleanly."""
        try:
            if self._context:
                await self._context.close()
            if self._browser:
                await self._browser.close()
            if self._playwright:
                await self._playwright.stop()
        except Exception as e:
            log_error(logger, e, "browser_close")
        finally:
            self._context    = None
            self._browser    = None
            self._playwright = None

    # -------------------------------------------------------------------------
    # Internal: Stealth Patches
    # -------------------------------------------------------------------------

    async def _apply_stealth_patches(self) -> None:
        """
        Inject JavaScript patches to hide Playwright automation signals.

        These patches override browser properties that bot detectors check:
        - navigator.webdriver
        - navigator.plugins
        - navigator.languages
        - window.chrome
        - Permissions API behavior
        """
        stealth_script = """
        // Hide webdriver flag
        Object.defineProperty(navigator, 'webdriver', {
            get: () => undefined,
        });

        // Spoof plugins array (real browsers have plugins)
        Object.defineProperty(navigator, 'plugins', {
            get: () => [1, 2, 3, 4, 5],
        });

        // Set realistic languages
        Object.defineProperty(navigator, 'languages', {
            get: () => ['en-IN', 'en-US', 'en'],
        });

        // Add chrome object (headless Chrome lacks this)
        window.chrome = {
            runtime: {},
            loadTimes: function() {},
            csi: function() {},
            app: {},
        };

        // Fix permissions API (headless returns 'denied' for notifications)
        const originalQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) => (
            parameters.name === 'notifications'
                ? Promise.resolve({ state: Notification.permission })
                : originalQuery(parameters)
        );
        """
        await self._context.add_init_script(stealth_script)
        log_browser_event(logger, "stealth_applied", "automation signals hidden")

    # -------------------------------------------------------------------------
    # Internal: Cookie Persistence
    # -------------------------------------------------------------------------

    async def _save_cookies(self) -> None:
        """Save current cookies to disk for session persistence."""
        if self._context is None:
            return
        try:
            cookies = await self._context.cookies()
            cookie_path = Path(self._config.cookie_storage_path)
            with open(cookie_path, "w", encoding="utf-8") as f:
                json.dump(cookies, f, indent=2)
            log_browser_event(logger, "cookies_saved", f"count={len(cookies)}")
        except Exception as e:
            log_error(logger, e, "save_cookies")

    async def _load_cookies(self) -> None:
        """Load saved cookies from disk into the current context."""
        cookie_path = Path(self._config.cookie_storage_path)
        if not cookie_path.exists():
            log_browser_event(logger, "cookies_load", "no saved cookies found — fresh session")
            return
        try:
            with open(cookie_path, "r", encoding="utf-8") as f:
                cookies = json.load(f)
            if cookies:
                await self._context.add_cookies(cookies)
                log_browser_event(logger, "cookies_loaded", f"count={len(cookies)}")
        except Exception as e:
            log_error(logger, e, "load_cookies")
