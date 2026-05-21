"""Inbox viewer — browse, search, and read emails."""

import streamlit as st
import pandas as pd
from datetime import datetime

from email_utils import (
    get_folder_list,
    fetch_emails,
    get_email_body,
    search_emails,
)

st.title("📥 Inbox")
st.markdown("Browse, search, and read your emails.")

if not st.session_state.get("connected"):
    st.warning("👈 Connect to your email account first (see sidebar on the main page).")
    st.stop()

mail = st.session_state.email_client

# --- Controls ---
col1, col2 = st.columns([1, 3])
with col1:
    folder = st.selectbox("Folder", get_folder_list(mail), key="inbox_folder")
with col2:
    search_term = st.text_input("Search (sender or subject)", placeholder="e.g. github.com")

page_size = st.slider("Emails per page", 10, 100, 50, step=10)

if "inbox_page" not in st.session_state:
    st.session_state.inbox_page = 0

# --- Fetch with search ---
if search_term:
    criteria = f'(OR SUBJECT "{search_term}" FROM "{search_term}")'
    try:
        ids = search_emails(mail, folder, criteria)
    except Exception:
        ids = []
else:
    try:
        ids = search_emails(mail, folder, "ALL")
    except Exception:
        ids = []

total = len(ids)
total_pages = max(1, (total + page_size - 1) // page_size)

col_a, col_b, col_c = st.columns([1, 2, 1])
with col_a:
    if st.button("⬅ Previous", disabled=st.session_state.inbox_page == 0):
        st.session_state.inbox_page = max(0, st.session_state.inbox_page - 1)
        st.rerun()
with col_c:
    if st.button("Next ➡", disabled=st.session_state.inbox_page >= total_pages - 1):
        st.session_state.inbox_page = min(total_pages - 1, st.session_state.inbox_page + 1)
        st.rerun()

st.caption(f"Page {st.session_state.inbox_page + 1} of {total_pages} ({total} emails)")

if total == 0:
    st.info(f"No emails found in **{folder}**.")
    st.stop()

# --- Paginate ---
start = st.session_state.inbox_page * page_size
page_ids = ids[start : start + page_size]

# --- Fetch metadata for this page ---
emails = fetch_emails(mail, folder, limit=page_size, offset=start)

if not emails:
    st.warning("Could not load emails for this page.")
    st.stop()

# --- Display ---
for em in emails:
    with st.expander(f"**{em['subject'][:100]}** — *{em['from'][:60]}* | {em['date'][:25]}"):
        st.caption(f"**From:** {em['from']}")
        st.caption(f"**Date:** {em['date']}")
        try:
            body = get_email_body(mail, em["id"].encode() if isinstance(em["id"], str) else em["id"])
            st.text(body[:5000])
        except Exception:
            st.warning("Could not load full email body.")
