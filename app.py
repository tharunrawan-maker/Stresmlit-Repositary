"""
app.py
Hospital KPI Performance Dashboard
-----------------------------------
Pulls live data from a Google Sheet (published as CSV) and renders an
interactive Streamlit dashboard with department filters, KPI cards,
trend comparisons (Today / MTD / Last Month), and achievement-vs-target
visuals.

Data source: Google Sheet, read via its public CSV export link.
"""

import re
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from kpi_utils import enrich_dataframe

# --------------------------------------------------------------------------
# PAGE CONFIG
# --------------------------------------------------------------------------
st.set_page_config(
    page_title="Hospital KPI Performance Dashboard",
    page_icon="🏥",
    layout="wide",
)

# --------------------------------------------------------------------------
# CONFIG: Google Sheet source
# --------------------------------------------------------------------------
# Put your sheet ID + gid (tab id) in Streamlit secrets, or paste directly below.
# How to get the CSV export link from a normal Google Sheet share link:
#   Share link looks like:
#     https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit?gid=<GID>#gid=<GID>
#   CSV export link is:
#     https://docs.google.com/spreadsheets/d/<SHEET_ID>/export?format=csv&gid=<GID>
# The sheet must be shared as "Anyone with the link can view".

DEFAULT_SHEET_ID = "PASTE_YOUR_GOOGLE_SHEET_ID_HERE"
DEFAULT_GID = "0"


def get_csv_url() -> str:
    """Build the Google Sheets CSV export URL from secrets or defaults (safe if no secrets.toml exists)."""
    sheet_id = DEFAULT_SHEET_ID
    gid = DEFAULT_GID
    try:
        sheet_id = st.secrets["SHEET_ID"]
    except Exception:
        pass
    try:
        gid = st.secrets["SHEET_GID"]
    except Exception:
        pass
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


# --------------------------------------------------------------------------
# DATA LOADING
# --------------------------------------------------------------------------
@st.cache_data(ttl=300, show_spinner=False)
def load_data(csv_url: str) -> pd.DataFrame:
    """Load raw KPI data from the Google Sheet CSV export."""
    df = pd.read_csv(csv_url)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def load_data_safe(csv_url: str):
    """Wrapper that returns (df, error_message)."""
    try:
        df = load_data(csv_url)
        return df, None
    except Exception as e:
        return None, str(e)


# --------------------------------------------------------------------------
# SIDEBAR: data source + filters
# --------------------------------------------------------------------------
st.sidebar.title("⚙️ Data Source")

sheet_url_input = st.sidebar.text_input(
    "Google Sheet CSV export URL",
    value=get_csv_url(),
    help=(
        "Paste the CSV export link of your published/shared Google Sheet here, "
        "or set SHEET_ID / SHEET_GID in Streamlit secrets so this fills in automatically."
    ),
)

uploaded_file = st.sidebar.file_uploader(
    "...or upload a CSV/XLSX directly (overrides the URL above)",
    type=["csv", "xlsx"],
)

raw_df, load_error = None, None

if uploaded_file is not None:
    try:
        if uploaded_file.name.endswith(".xlsx"):
            raw_df = pd.read_excel(uploaded_file)
        else:
            raw_df = pd.read_csv(uploaded_file)
        raw_df.columns = [str(c).strip() for c in raw_df.columns]
    except Exception as e:
        load_error = str(e)
else:
    raw_df, load_error = load_data_safe(sheet_url_input)

if st.sidebar.button("🔄 Refresh data"):
    st.cache_data.clear()
    st.rerun()

# --------------------------------------------------------------------------
# HANDLE LOAD FAILURE GRACEFULLY
# --------------------------------------------------------------------------
if load_error or raw_df is None or raw_df.empty:
    st.title("🏥 Hospital KPI Performance Dashboard")
    st.error(
        "**Couldn't load data from the Google Sheet.**\n\n"
        f"Details: `{load_error}`\n\n"
        "**Checklist:**\n"
        "- Sheet sharing is set to *Anyone with the link → Viewer*\n"
        "- The URL above is the CSV **export** link, not the normal edit link\n"
        "- The sheet/tab actually contains the KPI table with headers: "
        "`Department, Particulars, Today, MTD, Target, Last Month`\n\n"
        "You can also upload a CSV/XLSX file from the sidebar as a fallback."
    )
    st.stop()

# --------------------------------------------------------------------------
# VALIDATE REQUIRED COLUMNS BEFORE PROCESSING
# --------------------------------------------------------------------------
required_cols = ["Department", "Particulars", "Today", "MTD", "Target", "Last Month"]
missing_cols = [c for c in required_cols if c not in raw_df.columns]

if missing_cols:
    st.title("🏥 Hospital KPI Performance Dashboard")
    st.error(
        f"**Missing expected column(s): {missing_cols}**\n\n"
        f"Columns found in the sheet: {raw_df.columns.tolist()}\n\n"
        "Please check the header row in your Google Sheet matches the expected names "
        "(case-sensitive, no extra spaces)."
    )
    st.stop()

# --------------------------------------------------------------------------
# ENRICH DATA (parse Today/MTD/Target, compute achievement & status)
# --------------------------------------------------------------------------
try:
    df = enrich_dataframe(raw_df)
except Exception as e:
    st.error(f"Error processing KPI data: {e}")
    st.stop()

# --------------------------------------------------------------------------
# SIDEBAR FILTERS
# --------------------------------------------------------------------------
st.sidebar.markdown("---")
st.sidebar.title("🔍 Filters")

all_departments = sorted(df["Department"].dropna().unique().tolist())
selected_departments = st.sidebar.multiselect(
    "Select Department",
    options=all_departments,
    default=all_departments,
)

status_options = ["on_track", "off_track", "info", "na"]
status_labels = {
    "on_track": "✅ On Track",
    "off_track": "⚠️ Off Track",
    "info": "ℹ️ Informational",
    "na": "❔ No Data",
}
selected_statuses = st.sidebar.multiselect(
    "Filter by Status",
    options=status_options,
    default=status_options,
    format_func=lambda x: status_labels.get(x, x),
)

search_term = st.sidebar.text_input("Search KPI (Particulars)", value="")

filtered_df = df[df["Department"].isin(selected_departments)]
filtered_df = filtered_df[filtered_df["Status"].isin(selected_statuses)]
if search_term.strip():
    filtered_df = filtered_df[
        filtered_df["Particulars"].str.contains(search_term, case=False, na=False)
    ]

# --------------------------------------------------------------------------
# HEADER
# --------------------------------------------------------------------------
st.markdown("## 🏥 Hospital KPI Performance Dashboard")
st.caption("Live data pulled directly from Google Sheets")

# --------------------------------------------------------------------------
# TOP-LEVEL METRICS
# --------------------------------------------------------------------------
col1, col2, col3, col4 = st.columns(4)

total_kpis = len(filtered_df)
total_departments = filtered_df["Department"].nunique()
on_track_count = (filtered_df["Status"] == "on_track").sum()
off_track_count = (filtered_df["Status"] == "off_track").sum()
trackable = on_track_count + off_track_count
on_track_rate = (on_track_count / trackable * 100) if trackable > 0 else None

with col1:
    st.metric("Total KPIs", total_kpis)
with col2:
    st.metric("Departments", total_departments)
with col3:
    st.metric("On Track", int(on_track_count))
with col4:
    st.metric(
        "On-Track Rate",
        f"{on_track_rate:.1f}%" if on_track_rate is not None else "N/A",
    )

st.markdown("---")

if filtered_df.empty:
    st.warning("No KPIs match the current filters. Try widening your selection.")
    st.stop()

# --------------------------------------------------------------------------
# TABS
# --------------------------------------------------------------------------
tab_overview, tab_department, tab_table, tab_trends = st.tabs(
    ["📊 Overview", "🏬 By Department", "📋 Data Table", "📈 Trends"]
)

# ---------------- TAB 1: OVERVIEW ----------------
with tab_overview:
    c1, c2 = st.columns(2)

    with c1:
        st.subheader("Status Breakdown")
        status_counts = filtered_df["Status"].value_counts().reset_index()
        status_counts.columns = ["Status", "Count"]
        status_counts["Label"] = status_counts["Status"].map(status_labels)
        color_map = {
            "on_track": "#2ecc71",
            "off_track": "#e74c3c",
            "info": "#95a5a6",
            "na": "#34495e",
        }
        fig = px.pie(
            status_counts,
            names="Label",
            values="Count",
            color="Status",
            color_discrete_map={
                status_labels[k]: v for k, v in color_map.items()
            },
            hole=0.45,
        )
        fig.update_traces(textinfo="label+percent")
        fig.update_layout(showlegend=False, margin=dict(t=10, b=10, l=10, r=10))
        st.plotly_chart(fig, use_container_width=True)

    with c2:
        st.subheader("KPI Count by Department")
        dept_counts = filtered_df["Department"].value_counts().reset_index()
        dept_counts.columns = ["Department", "Count"]
        fig2 = px.bar(
            dept_counts.sort_values("Count"),
            x="Count",
            y="Department",
            orientation="h",
            color="Count",
            color_continuous_scale="Blues",
        )
        fig2.update_layout(
            showlegend=False, margin=dict(t=10, b=10, l=10, r=10), coloraxis_showscale=False
        )
        st.plotly_chart(fig2, use_container_width=True)

    st.subheader("Achievement % vs Target (where calculable)")
    achievement_df = filtered_df.dropna(subset=["Achievement_pct"]).copy()
    if achievement_df.empty:
        st.info("No KPIs in the current filter have a numeric achievement percentage.")
    else:
        achievement_df["Achievement_capped"] = achievement_df["Achievement_pct"].clip(upper=200)
        achievement_df = achievement_df.sort_values("Achievement_pct", ascending=True)
        fig3 = px.bar(
            achievement_df,
            x="Achievement_capped",
            y="Particulars",
            orientation="h",
            color="Status",
            color_discrete_map={"on_track": "#2ecc71", "off_track": "#e74c3c"},
            hover_data={"Achievement_pct": ":.1f", "Today": True, "Target": True},
            height=max(400, 22 * len(achievement_df)),
        )
        fig3.add_vline(x=100, line_dash="dash", line_color="gray")
        fig3.update_layout(
            xaxis_title="Achievement % (100% = target met, capped at 200% for display)",
            yaxis_title="",
            margin=dict(t=10, b=10, l=10, r=10),
        )
        st.plotly_chart(fig3, use_container_width=True)

# ---------------- TAB 2: BY DEPARTMENT ----------------
with tab_department:
    for dept in sorted(filtered_df["Department"].unique()):
        dept_df = filtered_df[filtered_df["Department"] == dept]
        on = (dept_df["Status"] == "on_track").sum()
        off = (dept_df["Status"] == "off_track").sum()
        with st.expander(f"**{dept}**  —  {len(dept_df)} KPIs  |  ✅ {on}  ⚠️ {off}", expanded=False):
            display_cols = ["Particulars", "Today", "MTD", "Target", "Last Month", "Achievement_pct", "Status"]
            show_df = dept_df[display_cols].copy()
            show_df["Achievement_pct"] = show_df["Achievement_pct"].apply(
                lambda x: f"{x:.1f}%" if pd.notna(x) else "—"
            )
            show_df["Status"] = show_df["Status"].map(status_labels)
            show_df.columns = ["KPI", "Today", "MTD", "Target", "Last Month", "Achievement", "Status"]
            st.dataframe(show_df, use_container_width=True, hide_index=True)

# ---------------- TAB 3: DATA TABLE ----------------
with tab_table:
    st.subheader("Full KPI Data")
    display_cols = [
        "Department", "Particulars", "Today", "MTD", "Target",
        "Last Month", "Achievement_pct", "MoM_change_pct", "Status",
    ]
    table_df = filtered_df[display_cols].copy()
    table_df["Achievement_pct"] = table_df["Achievement_pct"].apply(
        lambda x: f"{x:.1f}%" if pd.notna(x) else "—"
    )
    table_df["MoM_change_pct"] = table_df["MoM_change_pct"].apply(
        lambda x: f"{x:+.1f}%" if pd.notna(x) else "—"
    )
    table_df["Status"] = table_df["Status"].map(status_labels)
    table_df.columns = [
        "Department", "KPI", "Today", "MTD", "Target",
        "Last Month", "Achievement", "MoM Change", "Status",
    ]
    st.dataframe(table_df, use_container_width=True, hide_index=True)

    csv_bytes = table_df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "⬇️ Download filtered data as CSV",
        data=csv_bytes,
        file_name="hospital_kpi_filtered.csv",
        mime="text/csv",
    )

# ---------------- TAB 4: TRENDS ----------------
with tab_trends:
    st.subheader("Last Month vs MTD Comparison")
    trend_df = filtered_df.dropna(subset=["MTD_num", "LastMonth_num"]).copy()
    if trend_df.empty:
        st.info("No KPIs in the current filter have comparable numeric MTD/Last Month values.")
    else:
        kpi_choice = st.selectbox(
            "Choose a KPI to inspect", options=trend_df["Particulars"].tolist()
        )
        row = trend_df[trend_df["Particulars"] == kpi_choice].iloc[0]

        fig4 = go.Figure()
        fig4.add_trace(go.Bar(
            x=["Last Month", "MTD (This Month)"],
            y=[row["LastMonth_num"], row["MTD_num"]],
            marker_color=["#95a5a6", "#3498db"],
            text=[f"{row['LastMonth_num']:,.0f}", f"{row['MTD_num']:,.0f}"],
            textposition="auto",
        ))
        fig4.update_layout(
            title=f"{kpi_choice} — {row['Department']}",
            margin=dict(t=40, b=10, l=10, r=10),
            height=400,
        )
        st.plotly_chart(fig4, use_container_width=True)

        mom = row["MoM_change_pct"]
        if pd.notna(mom):
            arrow = "🔼" if mom > 0 else ("🔽" if mom < 0 else "➡️")
            st.metric("Month-over-Month Change", f"{mom:+.1f}%", delta=f"{arrow}")

        st.markdown("##### All KPIs — MTD vs Last Month")
        comp_df = trend_df[["Particulars", "MTD_num", "LastMonth_num"]].copy()
        comp_df = comp_df.melt(
            id_vars="Particulars", value_vars=["LastMonth_num", "MTD_num"],
            var_name="Period", value_name="Value"
        )
        comp_df["Period"] = comp_df["Period"].map(
            {"LastMonth_num": "Last Month", "MTD_num": "MTD"}
        )
        fig5 = px.bar(
            comp_df, x="Particulars", y="Value", color="Period",
            barmode="group", height=500,
        )
        fig5.update_layout(xaxis_tickangle=-45, margin=dict(t=10, b=10, l=10, r=10))
        st.plotly_chart(fig5, use_container_width=True)

# --------------------------------------------------------------------------
# FOOTNOTE on parsing limitations (important for clinical/finance trust)
# --------------------------------------------------------------------------
with st.expander("ℹ️ Notes on how targets are interpreted"):
    st.markdown("""
    - Targets like `>=80`, `<=4 hrs`, `100%` are parsed automatically into on-track/off-track logic.
    - Targets like `Monitor` or `Track Only` have no numeric threshold and are shown as **informational** only.
    - Range targets (e.g. `8-15/day`) are treated as on-track if the value falls within the range.
    - Some targets use shorthand that's inherently ambiguous in the source sheet
      (e.g. `1.5-5 /day` for ICU Revenue likely means *lakhs* per day, not literal units).
      These are parsed at face value — please verify financial/volume KPIs with ambiguous units
      directly against the source sheet.
    - This app does not modify your Google Sheet — it only reads from it.
    """)
