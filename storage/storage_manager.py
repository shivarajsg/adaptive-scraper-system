# =============================================================================
# storage/storage_manager.py
# Persists ScrapeResult data to SQLite, CSV, or JSON.
#
# Responsibilities:
#   - Save every ScrapeResult after each iteration
#   - Support SQLite (default), CSV, JSON — switchable via storage_config
#   - Attach full metadata: iteration, mode, health, timestamp
#   - Handle write errors gracefully (never crash the main loop)
#
# Does NOT:
#   - Make scraping decisions
#   - Transform or validate data
# =============================================================================

import asyncio
import csv
import json
import sqlite3
from pathlib import Path
from typing import List

from config.storage_config import StorageConfig
from constants import STORAGE_SQLITE, STORAGE_CSV, STORAGE_JSON
from core.scrape_result import ScrapeResult
from monitoring.logger import get_logger, log_error

logger = get_logger("storage_manager")


class StorageManager:
    """
    Saves ScrapeResults to the configured backend(s).
    SQLite is the default and safest for long-running sessions.
    """

    def __init__(self, config: StorageConfig):
        self._config = config
        # Ensure data directory exists
        for path in [config.sqlite_path, config.csv_path, config.json_path]:
            Path(path).parent.mkdir(parents=True, exist_ok=True)

    def setup(self) -> None:
        """
        One-time setup: create SQLite table and CSV header if needed.
        Call this once in main.py before starting the scheduler.
        """
        if self._config.backend == STORAGE_SQLITE or self._config.enable_multi_export:
            self._setup_sqlite()

        if self._config.backend == STORAGE_CSV or self._config.enable_multi_export:
            self._setup_csv()

        logger.info(
            f"Storage ready | backend={self._config.backend} | "
            f"multi_export={self._config.enable_multi_export}"
        )

    async def save(self, result: ScrapeResult) -> None:
        """
        Save a ScrapeResult. Errors are caught and logged — never propagated.
        The main loop must never crash due to a storage failure.
        """
        try:
            row = result.to_dict()

            if self._config.backend == STORAGE_SQLITE or self._config.enable_multi_export:
                await asyncio.get_event_loop().run_in_executor(
                    None, self._write_sqlite, row
                )

            if self._config.backend == STORAGE_CSV or self._config.enable_multi_export:
                await asyncio.get_event_loop().run_in_executor(
                    None, self._write_csv, row
                )

            if self._config.backend == STORAGE_JSON or self._config.enable_multi_export:
                await asyncio.get_event_loop().run_in_executor(
                    None, self._write_json, row
                )

        except Exception as e:
            log_error(logger, e, f"save:iteration={result.iteration}")

    # -------------------------------------------------------------------------
    # SQLite
    # -------------------------------------------------------------------------

    def _setup_sqlite(self) -> None:
        conn = sqlite3.connect(self._config.sqlite_path)
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {self._config.table_name} (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                status        TEXT,
                url           TEXT,
                iteration     INTEGER,
                target_name   TEXT,
                data          TEXT,
                error         TEXT,
                response_time REAL,
                timestamp     TEXT,
                mode          TEXT,
                health_score  REAL
            )
        """)
        conn.commit()
        conn.close()

    def _write_sqlite(self, row: dict) -> None:
        conn = sqlite3.connect(self._config.sqlite_path)
        conn.execute(
            f"""INSERT INTO {self._config.table_name}
                (status, url, iteration, target_name, data, error,
                 response_time, timestamp, mode, health_score)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                row["status"], row["url"], row["iteration"],
                row["target_name"], row["data"], row["error"],
                row["response_time"], row["timestamp"],
                row["mode"], row["health_score"],
            ),
        )
        conn.commit()
        conn.close()

    # -------------------------------------------------------------------------
    # CSV
    # -------------------------------------------------------------------------

    _CSV_FIELDS = [
        "status", "url", "iteration", "target_name", "data",
        "error", "response_time", "timestamp", "mode", "health_score",
    ]

    def _setup_csv(self) -> None:
        path = Path(self._config.csv_path)
        if not path.exists():
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=self._CSV_FIELDS)
                writer.writeheader()

    def _write_csv(self, row: dict) -> None:
        with open(self._config.csv_path, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self._CSV_FIELDS)
            writer.writerow({k: row.get(k, "") for k in self._CSV_FIELDS})

    # -------------------------------------------------------------------------
    # JSON
    # -------------------------------------------------------------------------

    def _write_json(self, row: dict) -> None:
        path = Path(self._config.json_path)
        records: List[dict] = []

        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    records = json.load(f)
            except (json.JSONDecodeError, IOError):
                records = []

        records.append(row)

        with open(path, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2, ensure_ascii=False)
