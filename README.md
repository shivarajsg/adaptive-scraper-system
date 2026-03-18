# Adaptive Web Scraping System

A long-running, production-style web scraping engine built in Python using Playwright. Designed to run continuously for 8–10 hours with human-like behavior, self-monitoring, anomaly detection, and automatic recovery from failures.

This is not a basic scraper. It is an adaptive system with a state machine control layer, rolling health scoring, schema drift detection, and a live observability dashboard.

---

## What This System Does

The scraper visits target URLs in a continuous loop. After every page load it validates the extracted data, checks for anomalies, updates a rolling health score, and decides whether to continue at normal speed, slow down, pause, or recover — all automatically.

When something goes wrong (block detected, page structure changed, network issue), the system responds intelligently rather than crashing. When everything is working, it stays out of the way and collects data quietly.

---

## Architecture

```
scraper_system/
│
├── main.py                        ← CLI entry point
├── constants.py                   ← All string literals centralized
│
├── config/
│   ├── base_config.py             ← All global settings (delays, retries, alerts)
│   └── storage_config.py         ← Switch SQLite / CSV / JSON via one flag
│
├── core/
│   ├── browser_manager.py        ← Playwright + stealth + cookie persistence
│   ├── scraper.py                ← Page visit + human-like scroll behavior
│   ├── extractor.py              ← CSS selector extraction with fallback lists
│   ├── response_validator.py     ← Block detection + silent poisoning detection
│   ├── anomaly_detector.py       ← HTML size, redirect, missing element detection
│   └── scrape_result.py          ← ScrapeResult dataclass (system data contract)
│
├── control/
│   ├── error_handler.py          ← Retry + exponential backoff + failure classification
│   └── scheduler.py              ← State machine brain (NORMAL→SLOW→PAUSE→RECOVERY)
│
├── monitoring/
│   ├── logger.py                 ← Scoped per-module structured logging
│   ├── metrics_exporter.py       ← Session metrics → JSON + JSONL history
│   ├── quality_tracker.py        ← Field extraction rates + schema drift detection
│   └── alerter.py                ← Telegram notifications on critical events
│
├── storage/
│   └── storage_manager.py        ← SQLite + CSV + JSON, config-switchable
│
├── targets/
│   ├── base_target.py            ← Abstract base all targets inherit from
│   ├── legalseva.py              ← Simple config-based target
│   └── amazon.py                 ← Complex class-based target
│
└── dashboard/
    └── app.py                    ← Streamlit live dashboard
```

---

## State Machine

The scheduler runs a 4-state machine driven by a rolling weighted health score:

```
NORMAL   → scraping at standard pace (2–5s delays)
SLOW     → increased delays (5–15s), triggered by health drop or soft anomaly
PAUSE    → full cooldown (10 min), triggered by block or circuit breaker
RECOVERY → gradual ramp back to normal over 5 successful iterations
```

Health score weights:
- Success  : +1.0
- Partial  : +0.5
- Failure  : −1.0
- Block    : −2.0

---

## Setup

**Requirements:** Python 3.11+

```bash
# 1. Create virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
source venv/bin/activate      # Mac/Linux

# 2. Install dependencies
pip install playwright aiofiles streamlit pandas

# 3. Install Playwright browser
playwright install chromium
```

---

## How to Run

**Basic run:**
```bash
python main.py --target legalseva
```

**With options:**
```bash
python main.py --target legalseva --max-hours 2 --storage sqlite --headless true
python main.py --target amazon   --max-hours 1 --headless false
python main.py --target legalseva --max-hours 0.05   # 3 minute test run
```

**CLI flags:**

| Flag | Default | Description |
|---|---|---|
| `--target` | required | `legalseva` or `amazon` |
| `--max-hours` | `10` | Maximum runtime in hours |
| `--storage` | `sqlite` | `sqlite`, `csv`, or `json` |
| `--headless` | `true` | `true` or `false` (show browser) |

**Run dashboard** (separate terminal):
```bash
streamlit run dashboard/app.py
```
Opens at `http://localhost:8501`

**Run with Docker:**
```bash
docker-compose up
```
Dashboard available at `http://localhost:8501`

---

## Output Files

After a run, the `data/` folder contains:

| File | Contents |
|---|---|
| `scraper_results.db` | All scraped data in SQLite |
| `metrics.json` | Latest session metrics |
| `metrics_history.jsonl` | One line per session, append-only |
| `quality_report.json` | Field extraction rates + drift status |
| `quality_history.jsonl` | Quality history across sessions |
| `session_summary.txt` | Human-readable session summary |
| `cookies.json` | Persisted browser session cookies |

Logs in `logs/`:
- `scraper.log` — full system log
- `errors.log` — errors only, for fast debugging

---

## Sample Output

```
2026-03-18 22:49:19 | INFO | main          | Scraper System Starting
2026-03-18 22:49:19 | INFO | main          | Target  : legalseva | URLs: 4
2026-03-18 22:49:20 | INFO | browser_manager | stealth_applied | cookies_loaded count=1
2026-03-18 22:49:20 | INFO | scheduler     | Scheduler started | mode=NORMAL
2026-03-18 22:49:30 | INFO | scheduler     | [ITERATION] iter=1 | status=success | mode=NORMAL | health=1.00 | response_time=9.25s
2026-03-18 22:49:40 | INFO | scheduler     | [ITERATION] iter=2 | status=success | mode=NORMAL | health=1.00 | response_time=4.56s
...
2026-03-18 22:52:24 | INFO | scheduler     | Session ended | total_iterations=17 | runtime=0.05h | final_health=1.00
2026-03-18 22:52:24 | INFO | browser_manager | cookies_saved | count=1
2026-03-18 22:52:25 | INFO | main          | System shutdown complete.
```

---

## How to Add a New Target

**Simple site (config-based):**

Create `targets/mysite.py`:
```python
from targets.base_target import BaseTarget, ValidationRules
from typing import Dict, List, Union

class MySiteTarget(BaseTarget):

    @property
    def name(self) -> str:
        return "mysite"

    @property
    def urls(self) -> List[str]:
        return ["https://mysite.com/page1", "https://mysite.com/page2"]

    @property
    def selectors(self) -> Dict[str, Union[str, List[str]]]:
        return {
            "title":   ["h1", "h2"],       # fallback list
            "content": "p",                # single selector
            "price":   ["span.price", ".cost"],
        }

    @property
    def validation_rules(self) -> ValidationRules:
        return ValidationRules(
            min_fields_extracted=2,
            required_fields=["title"],
        )
```

Then register it in `main.py` `load_target()` and run:
```bash
python main.py --target mysite
```

**Complex site (class-based):** Override `pre_scrape()` for login, `post_scrape()` for pagination. See `targets/amazon.py` for a full example.

---

## Enable Telegram Alerts

Open `config/base_config.py` and set:
```python
alerts: AlertConfig = field(default_factory=lambda: AlertConfig(
    enabled=True,
    telegram_token="your_bot_token_here",
    telegram_chat_id="your_chat_id_here",
))
```

Get your token from `@BotFather` on Telegram. Get chat ID from:
`https://api.telegram.org/bot<TOKEN>/getUpdates`

---

## Limitations

This system is designed for ethical, low-frequency scraping. Please read these before use:

- **Not fully undetectable.** Advanced bot protection systems (Cloudflare Enterprise, PerimeterX) may still detect and block this scraper.
- **Does not bypass CAPTCHAs.** CAPTCHA pages are detected, logged, and skipped — not solved.
- **Does not use illegal techniques.** No credential stuffing, no exploit-based bypasses, no rate-limit circumvention.
- **Runtime not guaranteed.** 8–10 hour stability depends on target site behavior and your network environment.
- **Not designed for high-frequency scraping.** Minimum 2 second delays between requests are enforced.
- **Always check robots.txt and Terms of Service** before scraping any site.

---

## Tech Stack

| Component | Technology |
|---|---|
| Browser automation | Playwright (Python) |
| Stealth patching | JavaScript injection via Playwright |
| Storage | SQLite (aiosqlite) + CSV + JSON |
| Dashboard | Streamlit + Pandas |
| Containerization | Docker + docker-compose |
| Logging | Python logging (structured, scoped) |
| Alerts | Telegram Bot API |

---

## Project Design Philosophy

Every design decision was made before writing code:

- **Scheduler owns all decisions.** It is the only module with full context.
- **Error handler owns execution resilience.** Retry logic never leaks into other modules.
- **Extractor and validator are separate.** One pulls data, the other judges it.
- **Browser restarts between iterations only.** Never mid-scrape.
- **All thresholds are configurable.** Nothing is hardcoded.
- **Failures are classified, not just counted.** The system knows the difference between a timeout, a block, and a network drop.
