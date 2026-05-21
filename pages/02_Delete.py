"""Delete emails page — date range, sender filter, dry-run safety."""

import streamlit as st
import time
from datetime import datetime

from email_utils import (
    search_emails,
    delete_emails,
    get_folder_list,
    get_email_body,
)
import email as email_lib
import db

st.title("🗑️ Delete Emails")
st.markdown("Delete emails in a date range or by sender. Dry-run is **on by default**.")

if not st.session_state.get("connected"):
    st.warning("👈 Connect to your email account first (see sidebar on the main page).")
    st.stop()

mail = st.session_state.email_client
provider = st.session_state.provider

# --- Controls ---
folder = st.selectbox("Folder", get_folder_list(mail), key="delete_folder")

col1, col2 = st.columns(2)
with col1:
    start_date = st.date_input("Start Date", value=datetime(2025, 1, 1).date(), key="del_start")
with col2:
    end_date = st.date_input("End Date", value=datetime.now().date(), key="del_end")

sender_filter = st.text_input("Filter by Sender (optional)", placeholder="e.g. @example.com")

dry_run = st.checkbox("Dry Run (Preview Only)", value=True, help="No emails will be deleted")

preview_btn = st.button("🔍 Preview", type="secondary")
delete_btn = st.button("🗑️ Delete Emails", type="primary", disabled=dry_run)

# --- Session state ---
if "delete_preview_ids" not in st.session_state:
    st.session_state.delete_preview_ids = []

# --- Preview ---
if preview_btn:
    start_str = start_date.strftime("%d-%b-%Y")
    end_str = end_date.strftime("%d-%b-%Y")
    criteria = f"(SINCE {start_str} BEFORE {end_str})"

    with st.spinner("Searching..."):
        email_ids = search_emails(mail, folder, criteria)
        st.session_state.delete_preview_ids = email_ids

    if not email_ids:
        st.info("No emails match the selected criteria.")
    else:
        filtered = email_ids
        if sender_filter:
            filtered = []
            for eid in email_ids[:200]:
                try:
                    body = get_email_body(mail, eid)
                    if sender_filter.lower() in body.lower():
                        filtered.append(eid)
                except Exception:
                    continue
            st.session_state.delete_preview_ids = filtered

        st.success(f"Found **{len(filtered)}** emails")
        st.subheader("📋 Preview (first 20)")
        for eid in filtered[:20]:
            try:
                _, msg_data = mail.fetch(eid, "(RFC822)")
                msg = email_lib.message_from_bytes(msg_data[0][1])
                subject = msg["subject"] or "(No Subject)"
                date_str = msg["date"] or "Unknown"
                st.write(f"**{date_str[:20]}** | {subject[:90]}")
            except Exception:
                pass

# --- Delete ---
if delete_btn and not dry_run:
    email_ids = st.session_state.delete_preview_ids

    if not email_ids:
        override = st.checkbox("No preview run. Delete all matching emails anyway?")
        if override:
            start_str = start_date.strftime("%d-%b-%Y")
            end_str = end_date.strftime("%d-%b-%Y")
            criteria = f"(SINCE {start_str} BEFORE {end_str})"
            email_ids = search_emails(mail, folder, criteria)

    if email_ids:
        confirm = st.checkbox(f"I understand: **{len(email_ids)}** emails will be permanently deleted.")
        if confirm:
            if st.button("⚠️ Confirm Delete", type="primary"):
                progress_bar = st.progress(0)
                status_text = st.empty()
                deleted = 0

                for i, eid in enumerate(email_ids):
                    try:
                        status_text.text(f"Deleting {i + 1}/{len(email_ids)}")
                        progress_bar.progress((i + 1) / len(email_ids))
                        mail.store(eid, "+FLAGS", "\\Deleted")
                        deleted += 1
                        time.sleep(0.03)
                    except Exception:
                        continue

                mail.expunge()
                db.remove_from_cache(email_ids, folder)
                progress_bar.progress(1.0)
                st.success(f"✅ **{deleted}** emails deleted!")
    else:
        st.warning("Please preview first or check the override box.")

st.caption("⚠️ Always test with **Dry Run** enabled first!")
