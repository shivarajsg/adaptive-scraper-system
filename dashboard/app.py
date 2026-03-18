# =============================================================================
# dashboard/app.py
# Minimal Streamlit dashboard for the scraper system.
#
# Shows:
#   - Health score over time (graph)
#   - Current mode (NORMAL / SLOW / PAUSE / RECOVERY)
#   - Total iteration count
#   - Success rate
#   - Recent iteration log
#   - Session metrics from metrics.json
#
# Run separately:
#   streamlit run dashboard/app.py
#
# Reads directly from:
#   data/scraper_results.db  → live iteration data
#   data/metrics.json        → latest session summary
#   data/quality_report.json → drift status
# =============================================================================

import json
import sqlite3
import time
from pathlib import Path

import streamlit as st
import pandas as pd

# -------------------------------------------------------------------------
# Page config
# -------------------------------------------------------------------------

st.set_page_config(
    page_title="Scraper Dashboard",
    page_icon="🕷️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# -------------------------------------------------------------------------
# Constants
# -------------------------------------------------------------------------

DB_PATH      = Path("data/scraper_results.db")
METRICS_PATH = Path("data/metrics.json")
QUALITY_PATH = Path("data/quality_report.json")

MODE_COLORS = {
    "NORMAL":   "🟢",
    "SLOW":     "🟡",
    "PAUSE":    "🔴",
    "RECOVERY": "🔵",
}

# -------------------------------------------------------------------------
# Data loaders
# -------------------------------------------------------------------------

@st.cache_data(ttl=5)  # refresh every 5 seconds
def load_iterations():
    """Load all scrape results from SQLite."""
    if not DB_PATH.exists():
        return pd.DataFrame()
    try:
        conn = sqlite3.connect(str(DB_PATH))
        df = pd.read_sql_query(
            "SELECT * FROM scrape_results ORDER BY rowid DESC LIMIT 200",
            conn
        )
        conn.close()
        return df
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=5)
def load_metrics():
    """Load latest session metrics."""
    if not METRICS_PATH.exists():
        return {}
    try:
        with open(METRICS_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


@st.cache_data(ttl=10)
def load_quality():
    """Load latest quality report."""
    if not QUALITY_PATH.exists():
        return {}
    try:
        with open(QUALITY_PATH) as f:
            return json.load(f)
    except Exception:
        return {}


# -------------------------------------------------------------------------
# Dashboard layout
# -------------------------------------------------------------------------

st.title("🕷️ Scraper System Dashboard")
st.caption("Auto-refreshes every 5 seconds")

# Auto-refresh
refresh = st.empty()

df      = load_iterations()
metrics = load_metrics()
quality = load_quality()

# -------------------------------------------------------------------------
# Row 1: Key metrics
# -------------------------------------------------------------------------

col1, col2, col3, col4 = st.columns(4)

if not df.empty:
    latest_mode   = df.iloc[0]["mode"] if "mode" in df.columns else "N/A"
    total_iters   = len(df)
    success_count = len(df[df["status"] == "success"])
    success_rate  = success_count / total_iters if total_iters > 0 else 0
    latest_health = df.iloc[0]["health_score"] if "health_score" in df.columns else 0

    mode_emoji = MODE_COLORS.get(latest_mode, "⚪")

    col1.metric("Current Mode", f"{mode_emoji} {latest_mode}")
    col2.metric("Total Iterations", total_iters)
    col3.metric("Success Rate", f"{success_rate:.0%}")
    col4.metric("Latest Health Score", f"{latest_health:.2f}")
else:
    col1.metric("Current Mode", "—")
    col2.metric("Total Iterations", 0)
    col3.metric("Success Rate", "—")
    col4.metric("Latest Health Score", "—")
    st.info("No data yet. Start the scraper with: `python main.py --target legalseva`")

st.divider()

# -------------------------------------------------------------------------
# Row 2: Health score graph
# -------------------------------------------------------------------------

st.subheader("📈 Health Score Over Time")

if not df.empty and "health_score" in df.columns:
    chart_df = df[["iteration", "health_score", "mode", "status"]].copy()
    chart_df = chart_df.sort_values("iteration")

    st.line_chart(
        chart_df.set_index("iteration")["health_score"],
        use_container_width=True,
        height=250,
        color="#00cc88",
    )

    # Mode transition markers
    mode_changes = chart_df[chart_df["mode"] != chart_df["mode"].shift()]
    if not mode_changes.empty:
        st.caption("Mode transitions: " + " → ".join(
            f"{row['mode']} (iter {row['iteration']})"
            for _, row in mode_changes.iterrows()
        ))
else:
    st.info("Health score graph will appear after first scrape run.")

st.divider()

# -------------------------------------------------------------------------
# Row 3: Session metrics + Quality report
# -------------------------------------------------------------------------

col_left, col_right = st.columns(2)

with col_left:
    st.subheader("📊 Session Metrics")
    if metrics:
        st.json({
            "target":           metrics.get("target", "—"),
            "runtime":          f"{metrics.get('runtime_hours', 0):.3f}h",
            "iterations":       metrics.get("total_iterations", 0),
            "success_rate":     f"{metrics.get('success_rate', 0):.0%}",
            "avg_response":     f"{metrics.get('avg_response_time', 0):.2f}s",
            "avg_health":       metrics.get("avg_health_score", 0),
            "mode_distribution": metrics.get("mode_distribution", {}),
        })
    else:
        st.info("Metrics available after session ends.")

with col_right:
    st.subheader("🔍 Data Quality")
    if quality:
        drift = quality.get("drift_detected", False)
        if drift:
            st.error(f"⚠️ Schema drift detected in {len(quality.get('drift_fields', []))} field(s)")
            for f in quality.get("drift_fields", []):
                st.write(
                    f"• **{f['field']}**: "
                    f"{f['previous_rate']:.0%} → {f['current_rate']:.0%} "
                    f"(drop: {f['drop']:.0%})"
                )
        else:
            st.success("✅ No schema drift detected")

        curr = quality.get("current_session", {})
        if curr:
            st.write("**Field extraction rates (current session):**")
            for field, rate in curr.items():
                if not field.startswith("_"):
                    bar = "█" * int(rate * 10) + "░" * (10 - int(rate * 10))
                    st.write(f"`{field:<20}` {bar} {rate:.0%}")
    else:
        st.info("Quality report available after session ends.")

st.divider()

# -------------------------------------------------------------------------
# Row 4: Recent iterations log
# -------------------------------------------------------------------------

st.subheader("📋 Recent Iterations")

if not df.empty:
    display_cols = ["iteration", "status", "mode", "health_score",
                    "response_time", "url"]
    available = [c for c in display_cols if c in df.columns]
    recent = df[available].head(20).copy()

    # Color status column
    def style_status(val):
        colors = {
            "success": "color: #00cc88",
            "partial": "color: #ffaa00",
            "failure": "color: #ff4444",
            "block":   "color: #ff0066",
        }
        return colors.get(val, "")

    if "status" in recent.columns:
        st.dataframe(
            recent.style.applymap(style_status, subset=["status"]),
            use_container_width=True,
            height=400,
        )
    else:
        st.dataframe(recent, use_container_width=True, height=400)
else:
    st.info("Iteration log will appear here once scraping starts.")

# -------------------------------------------------------------------------
# Auto-refresh every 5 seconds
# -------------------------------------------------------------------------

st.markdown("---")
st.caption(f"Last updated: {time.strftime('%H:%M:%S')} | Refresh interval: 5s")

# Force rerun every 5 seconds
time.sleep(5)
st.rerun()
