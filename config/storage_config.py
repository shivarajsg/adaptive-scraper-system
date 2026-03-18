# =============================================================================
# config/storage_config.py
# Storage backend configuration.
# Switch between SQLite, CSV, and JSON by changing ONE value.
# =============================================================================

from dataclasses import dataclass
from constants import STORAGE_SQLITE, STORAGE_CSV, STORAGE_JSON


@dataclass
class StorageConfig:
    """
    Controls which storage backend the storage_manager uses.

    backend options:
        STORAGE_SQLITE  → "sqlite"  (default, safest for long runs)
        STORAGE_CSV     → "csv"     (simple, portable)
        STORAGE_JSON    → "json"    (easy to inspect)

    All three can be enabled simultaneously by setting
    enable_multi_export = True.
    """

    # Primary backend
    backend: str = STORAGE_SQLITE

    # Export to all three simultaneously
    enable_multi_export: bool = False

    # File paths
    sqlite_path: str = "data/scraper_results.db"
    csv_path:    str = "data/scraper_results.csv"
    json_path:   str = "data/scraper_results.json"

    # SQLite table name
    table_name: str = "scrape_results"
