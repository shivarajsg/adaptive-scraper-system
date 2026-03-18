#!/usr/bin/env python3
# =============================================================================
# main.py
# Entry point for the long-running scraper system.
#
# Usage:
#   python main.py --target legalseva
#   python main.py --target amazon
#   python main.py --target legalseva --storage csv
#   python main.py --target legalseva --max-hours 4
#
# LIMITATIONS (documented honestly):
#   - This system is NOT fully undetectable by advanced bot protection systems.
#   - It does NOT bypass Cloudflare, CAPTCHA solvers, or exploit-based techniques.
#   - It does NOT guarantee uninterrupted execution for the full 10 hours.
#     Runtime stability depends on the target site's behavior and your environment.
#   - It is NOT designed for high-frequency or aggressive scraping.
#   - It is designed for ethical, low-frequency, respectful scraping only.
#   - Always check a site's robots.txt and Terms of Service before scraping.
# =============================================================================

import argparse
import asyncio
import sys

# ---------------------------------------------------------------------------
# Argument Parsing
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Long-running adaptive web scraper with human-like behavior.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py --target legalseva
  python main.py --target amazon --storage csv
  python main.py --target legalseva --max-hours 2 --headless false

Targets:
  legalseva  → Simple config-based target (legalseva.co.in)
  amazon     → Complex class-based target (Amazon product search)
        """,
    )

    parser.add_argument(
        "--target",
        type=str,
        required=True,
        choices=["legalseva", "amazon"],
        help="Which target site to scrape",
    )
    parser.add_argument(
        "--storage",
        type=str,
        default="sqlite",
        choices=["sqlite", "csv", "json"],
        help="Storage backend (default: sqlite)",
    )
    parser.add_argument(
        "--max-hours",
        type=float,
        default=10.0,
        help="Maximum runtime in hours (default: 10)",
    )
    parser.add_argument(
        "--headless",
        type=str,
        default="true",
        choices=["true", "false"],
        help="Run browser headless (default: true)",
    )

    return parser.parse_args()


# ---------------------------------------------------------------------------
# Target Registry
# ---------------------------------------------------------------------------

def load_target(target_name: str):
    """Load target by name. Add new targets here."""
    if target_name == "legalseva":
        from targets.legalseva import LegalSevaTarget
        return LegalSevaTarget()
    elif target_name == "amazon":
        from targets.amazon import AmazonTarget
        return AmazonTarget()
    else:
        print(f"Unknown target: {target_name}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main() -> None:
    args = parse_args()

    # --- Config ---
    from config.base_config import BaseConfig
    from config.storage_config import StorageConfig
    from constants import STORAGE_SQLITE, STORAGE_CSV, STORAGE_JSON

    config = BaseConfig()
    config.scheduler.max_runtime = args.max_hours * 3600
    config.browser.headless = args.headless.lower() == "true"

    storage_map = {"sqlite": STORAGE_SQLITE, "csv": STORAGE_CSV, "json": STORAGE_JSON}
    storage_config = StorageConfig(backend=storage_map[args.storage])

    # --- Target ---
    target = load_target(args.target)

    # --- Logger ---
    from monitoring.logger import get_logger
    logger = get_logger("main")
    logger.info("=" * 60)
    logger.info(f"  Scraper System Starting")
    logger.info(f"  Target  : {target.name}")
    logger.info(f"  URLs    : {len(target.urls)}")
    logger.info(f"  Storage : {args.storage}")
    logger.info(f"  Runtime : {args.max_hours}h max")
    logger.info(f"  Headless: {config.browser.headless}")
    logger.info("=" * 60)

    # --- Storage setup ---
    from storage.storage_manager import StorageManager
    storage_manager = StorageManager(storage_config)
    storage_manager.setup()

    # --- Browser ---
    from core.browser_manager import BrowserManager
    browser_manager = BrowserManager(config.browser)
    await browser_manager.start()

    # --- Core modules ---
    from core.scraper import Scraper
    from core.extractor import Extractor
    from core.response_validator import ResponseValidator
    scraper   = Scraper(browser_manager, config.browser)
    extractor = Extractor()
    validator = ResponseValidator()

    # --- Control layer ---
    from control.error_handler import ErrorHandler
    from control.scheduler import Scheduler
    error_handler = ErrorHandler(
        scraper=scraper,
        extractor=extractor,
        validator=validator,
        browser_manager=browser_manager,
        retry_config=config.retry,
    )
    scheduler = Scheduler(
        error_handler=error_handler,
        browser_manager=browser_manager,
        storage_manager=storage_manager,
        target=target,
        config=config,
    )

    # --- Run ---
    try:
        await scheduler.run()
    finally:
        await browser_manager.stop()
        logger.info("System shutdown complete.")


if __name__ == "__main__":
    asyncio.run(main())
