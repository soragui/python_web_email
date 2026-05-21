"""Email statistics dashboard — volume charts and top senders."""

import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import datetime, timedelta

from email_utils import (
    get_folder_list,
    get_folder_stats,
    fetch_emails,
    search_emails,
)
import db

st.title("📊 Inbox Statistics")
st.markdown("Email volume, senders, and patterns in your inbox.")

if not st.session_state.get("connected"):
    st.warning("👈 Connect to your email account first (see sidebar on the main page).")
    st.stop()

mail = st.session_state.email_client

folder = st.selectbox("Folder", get_folder_list(mail), key="stats_folder")

if st.button("🔄 Refresh Stats", type="primary"):
    with st.spinner("Fetching email metadata..."):
        emails = fetch_emails(mail, folder, limit=2000)
        if emails:
            db.upsert_emails(emails, folder)
            current_ids = [e["id"] for e in emails]
            db.prune_stale(folder, current_ids)
        st.rerun()

# --- Live counts from IMAP (always fresh) ---
st.subheader("📬 Volume Overview")
try:
    stats = get_folder_stats(mail, folder)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total", stats["total"])
    c2.metric("Today", stats["today"])
    c3.metric("This Week", stats["this_week"])
    c4.metric("This Month", stats["this_month"])
except Exception as e:
    st.error(f"Could not load stats: {e}")

# --- Top Senders from cache ---
st.subheader("👤 Top Senders")
try:
    senders = db.top_senders(folder, limit=10)
    if senders:
        df_senders = pd.DataFrame(senders, columns=["Sender", "Count"])
        fig = px.bar(
            df_senders,
            x="Count",
            y="Sender",
            orientation="h",
            title="Top Senders",
            color="Count",
            color_continuous_scale="Blues",
        )
        fig.update_layout(yaxis=dict(categoryorder="total ascending"))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Refresh stats to see top senders.")
except Exception as e:
    st.error(f"Could not load sender data: {e}")

# --- Email per day (from recent fetch) ---
st.subheader("📈 Daily Volume (last 30 days)")
try:
    per_day = db.emails_per_day(folder, days=30)
    if per_day:
        df_day = pd.DataFrame(per_day, columns=["Date", "Count"])
        fig2 = px.line(df_day, x="Date", y="Count", title="Emails per Day", markers=True)
        st.plotly_chart(fig2, use_container_width=True)
    else:
        st.info("Refresh stats to see daily trends.")
except Exception as e:
    st.error(f"Could not load daily volume: {e}")

# --- Fetch and cache on first load if cache is stale ---
age = db.cache_age(folder)
if age is None:
    st.info("No cached data yet. Click **Refresh Stats** to populate the cache.")
elif age > 1:
    st.caption(f"Cache is {age:.0f} hours old. Click Refresh Stats to update.")
else:
    st.caption(f"Cache updated {age:.1f} hours ago.")
