"""Live dashboard for the energy forecasting and battery arbitrage system.

Reads only from Postgres. No model loading, no MLflow, no S3.
"""

import os
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import psycopg2
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src" / "cloud_mlops_energy"))
import battery  # noqa: E402

st.set_page_config(page_title="NEM Energy MLOps", page_icon="⚡", layout="wide")

TZ = "Australia/Brisbane"
REGION = "SA1"

# Categorical slots in fixed order, stepped per surface. Never cycled.
LIGHT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]
DARK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"]
REGIONS = ["NSW1", "QLD1", "SA1", "TAS1", "VIC1"]


def theme():
    try:
        return st.context.theme.type
    except Exception:
        return st.get_option("theme.base") or "light"


IS_DARK = theme() == "dark"
SERIES = DARK if IS_DARK else LIGHT
SURFACE = "#191919" if IS_DARK else "#ffffff"
TEXT = "#efefef" if IS_DARK else "#191919"
MUTED = "#9c9c9c" if IS_DARK else "#666666"
GRID = "#2e2e2e" if IS_DARK else "#ececec"

st.markdown(
    """
    <style>
      .block-container {padding-top: 2.2rem; padding-bottom: 1rem;}
      [data-testid="stMetricValue"] {font-size: 1.45rem;}
      h3 {margin-bottom: 0.1rem; font-size: 1rem; font-weight: 600;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------- Data ----------

def database_url():
    """Read-only dashboard credential. Streamlit secrets when deployed, .env locally."""
    try:
        return st.secrets["DASHBOARD_DATABASE_URL"]
    except Exception:
        from dotenv import load_dotenv
        load_dotenv()
        return os.getenv("DASHBOARD_DATABASE_URL")


@st.cache_data(ttl=300)
def query(sql, params=None):
    conn = psycopg2.connect(database_url())
    try:
        return pd.read_sql(sql, conn, params=params)
    finally:
        conn.close()


prices = query(
    """
    SELECT region, interval_ts, price
    FROM prices
    WHERE interval_ts >= NOW() - INTERVAL '48 hours'
    ORDER BY interval_ts
    """
)

accuracy = query(
    """
    SELECT f.target_ts, f.predicted, p.price AS actual, f.model_version
    FROM forecasts f
    JOIN prices p ON p.region = f.region AND p.interval_ts = f.target_ts
    WHERE f.region = %s AND f.target_ts >= NOW() - INTERVAL '48 hours'
    ORDER BY f.target_ts
    """,
    (REGION,),
)

dispatch = query(
    """
    SELECT f.interval_ts, p.price, f.predicted
    FROM forecasts f
    JOIN prices p ON p.region = f.region AND p.interval_ts = f.interval_ts
    WHERE f.region = %s AND f.interval_ts >= NOW() - INTERVAL '7 days'
    ORDER BY f.interval_ts
    """,
    (REGION,),
)


# ---------- Chart helpers ----------

def midnights(series):
    """Timestamps of each local midnight inside the window, for separators."""
    if series.empty:
        return pd.DataFrame({"t": []})
    days = pd.date_range(
        series.min().ceil("D"), series.max().floor("D"), freq="D", tz=series.dt.tz
    )
    return pd.DataFrame({"t": days})


def time_chart(df, value_col, series_col, title, colors, height=250, fmt="$,.0f"):
    """Multi-series time chart with day separators and a hover crosshair."""
    base = alt.Chart(df)

    sep = (
        alt.Chart(midnights(df["t"]))
        .mark_rule(color=MUTED, strokeDash=[2, 3], opacity=0.55, strokeWidth=1)
        .encode(x="t:T")
    )

    axis_x = alt.Axis(
        format="%a %-d %b",
        labelAngle=0,
        tickCount="day",
        grid=False,
        labelColor=MUTED,
        domainColor=GRID,
        tickColor=GRID,
        labelFontSize=11,
        title=None,
    )
    axis_y = alt.Axis(
        format=fmt,
        grid=True,
        gridColor=GRID,
        labelColor=MUTED,
        domain=False,
        ticks=False,
        labelFontSize=11,
        title=None,
    )

    lines = base.mark_line(strokeWidth=2, interpolate="monotone").encode(
        x=alt.X("t:T", axis=axis_x),
        y=alt.Y(f"{value_col}:Q", axis=axis_y),
        color=alt.Color(
            f"{series_col}:N",
            scale=alt.Scale(domain=list(df[series_col].unique()), range=colors),
            legend=alt.Legend(
                orient="top", direction="horizontal", title=None,
                labelColor=TEXT, labelFontSize=11, symbolStrokeWidth=3,
            ),
        ),
    )

    hover = alt.selection_point(
        fields=["t"], nearest=True, on="pointerover", empty=False, clear="pointerout"
    )
    crosshair = (
        base.mark_rule(color=MUTED, strokeWidth=1)
        .encode(
            x="t:T",
            tooltip=[
                alt.Tooltip("t:T", title="Time", format="%a %-d %b, %H:%M"),
                alt.Tooltip(f"{series_col}:N", title=""),
                alt.Tooltip(f"{value_col}:Q", title="$/MWh", format=",.2f"),
            ],
        )
        .add_params(hover)
        .transform_filter(hover)
    )
    points = lines.mark_point(size=48, filled=True).transform_filter(hover)

    return (
        alt.layer(sep, lines, crosshair, points)
        .properties(height=height, title=alt.Title(title, color=TEXT, fontSize=13, anchor="start"))
        .configure_view(stroke=None)
        .configure(background=SURFACE)
    )


def area_chart(df, value_col, title, height=210):
    """Single-series cumulative chart. No legend: one series needs none."""
    sep = (
        alt.Chart(midnights(df["t"]))
        .mark_rule(color=MUTED, strokeDash=[2, 3], opacity=0.55, strokeWidth=1)
        .encode(x="t:T")
    )
    line = (
        alt.Chart(df)
        .mark_line(strokeWidth=2, color=SERIES[0])
        .encode(
            x=alt.X(
                "t:T",
                axis=alt.Axis(
                    format="%a %-d %b", labelAngle=0, tickCount="day", grid=False,
                    labelColor=MUTED, domainColor=GRID, tickColor=GRID,
                    labelFontSize=11, title=None,
                ),
            ),
            y=alt.Y(
                f"{value_col}:Q",
                axis=alt.Axis(
                    format="$,.0f", grid=True, gridColor=GRID, labelColor=MUTED,
                    domain=False, ticks=False, labelFontSize=11, title=None,
                ),
            ),
            tooltip=[
                alt.Tooltip("t:T", title="Time", format="%a %-d %b, %H:%M"),
                alt.Tooltip(f"{value_col}:Q", title="Revenue", format="$,.2f"),
            ],
        )
    )
    return (
        alt.layer(sep, line)
        .properties(height=height, title=alt.Title(title, color=TEXT, fontSize=13, anchor="start"))
        .configure_view(stroke=None)
        .configure(background=SURFACE)
    )


# ---------- Header ----------

st.markdown("### ⚡ NEM energy forecasting and battery arbitrage")
st.caption(
    "Five-minute spot prices from the Australian National Electricity Market, ingested hourly "
    "into cloud Postgres. A LightGBM model forecasts one hour ahead and is retrained nightly; "
    "a simulated 2 MWh battery trades against its forecasts."
)

latest = prices[prices.region == REGION].iloc[-1]
mae = (accuracy.predicted - accuracy.actual).abs().mean() if len(accuracy) else float("nan")

c1, c2, c3, c4 = st.columns(4)
c1.metric(f"{REGION} spot price", f"${latest.price:,.0f}/MWh")
c2.metric("Forecast MAE, 48h", f"${mae:,.2f}" if len(accuracy) else "n/a")
c3.metric("Champion model", f"v{accuracy.model_version.iloc[-1]}" if len(accuracy) else "n/a")
c4.metric(
    "Last reading",
    latest.interval_ts.tz_convert(TZ).strftime("%d %b, %H:%M").lstrip("0"),
)

st.divider()


# ---------- Spot prices ----------

wide = prices.assign(t=prices.interval_ts.dt.tz_convert(TZ))[["t", "region", "price"]]
order = [r for r in REGIONS if r in set(wide.region)]
wide["region"] = pd.Categorical(wide.region, categories=order, ordered=True)

st.altair_chart(
    time_chart(
        wide.sort_values("region"), "price", "region",
        "Spot price by region, last 48 hours", SERIES[: len(order)], height=330,
    ),
    use_container_width=True,
)
st.caption(
    "South Australia swings hardest of the five regions. It settles below zero around 28% of "
    "intervals, because rooftop solar floods the grid through the middle of the day."
)
with st.expander("Table view"):
    st.dataframe(wide.tail(300), use_container_width=True, hide_index=True)

st.divider()


# ---------- Forecast against actual ----------

if len(accuracy):
    long = (
        accuracy.assign(t=accuracy.target_ts.dt.tz_convert(TZ))
        .melt(id_vars="t", value_vars=["actual", "predicted"],
              var_name="series", value_name="price")
    )
    st.altair_chart(
        time_chart(
            long, "price", "series",
            f"{REGION}: forecast against actual, last 48 hours", SERIES[:2], height=330,
        ),
        use_container_width=True,
    )
    st.caption(
        f"Each forecast is made one hour before the interval it describes. Mean absolute error "
        f"over this window is ${mae:,.2f}/MWh, against a persistence baseline of $20.88 on the "
        f"held-out validation split."
    )
    with st.expander("Table view"):
        st.dataframe(long.tail(300), use_container_width=True, hide_index=True)
else:
    st.info("No overlapping forecasts yet. Wait for the hourly job to run.")

st.divider()


# ---------- Battery ----------

if len(dispatch):
    soc, total = 0.0, 0.0
    rows = []
    for row in dispatch.itertuples():
        action = battery.decide(row.price, row.predicted, soc)
        soc, cash = battery.step(soc, action, row.price)
        total += cash
        rows.append((row.interval_ts, soc, total, action))

    sim = pd.DataFrame(rows, columns=["interval_ts", "soc", "revenue", "action"])
    sim["t"] = sim.interval_ts.dt.tz_convert(TZ)
    traded = int((sim.action != "idle").sum())

    b1, b2, b3, b4 = st.columns(4)
    b1.metric("Battery revenue, 7d", f"${total:,.0f}")
    b2.metric("Trades", f"{traded:,}")
    b3.metric("Charge level", f"{sim.soc.iloc[-1]:.2f} MWh")
    b4.metric("Idle", f"{1 - traded / max(len(sim), 1):.0%}")

    st.altair_chart(
        area_chart(sim[["t", "revenue"]], "revenue",
                   "Cumulative battery revenue, last 7 days", height=300),
        use_container_width=True,
    )
    st.caption(
        "Cumulative cashflow after round-trip losses and degradation cost. The policy charges "
        "when the model expects a rise worth more than the cost of the cycle, and discharges "
        "when it expects a fall. On a 59-day held-out backtest it finished 2.2% behind a "
        "clock-based benchmark that ignores the model entirely; the repository README explains why."
    )
    with st.expander("Table view"):
        st.dataframe(
            sim[["t", "action", "soc", "revenue"]].tail(300),
            use_container_width=True, hide_index=True,
        )
else:
    st.info("Not enough overlapping data for the battery simulation yet.")
