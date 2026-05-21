"""AI-powered email summarization — single email, thread, or digest."""

import streamlit as st
import os
from datetime import datetime, timedelta

from email_utils import (
    get_folder_list,
    fetch_emails,
    get_email_body,
    search_emails,
)

st.title("🤖 AI Summarize")
st.markdown("Summarize emails with AI. Single email, thread, or daily/weekly digest.")

if not st.session_state.get("connected"):
    st.warning("👈 Connect to your email account first (see sidebar on the main page).")
    st.stop()

mail = st.session_state.email_client

# --- Controls ---
mode = st.radio("Mode", ["📧 Single Email", "🧵 Thread by Subject", "📆 Daily/Weekly Digest"], horizontal=True)

folder = st.selectbox("Folder", get_folder_list(mail), key="summary_folder")

# --- AI config ---
api_key = os.environ.get("AI_API_KEY", "")
api_base = st.text_input("API Base URL", value="https://api.openai.com/v1", help="Set for Ollama, Anthropic, etc.")
model = st.text_input("Model", value="gpt-4o-mini")

# --- Prepare emails based on mode ---
email_bodies = []
email_meta = []

if mode == "📧 Single Email":
    emails = fetch_emails(mail, folder, limit=20)
    if emails:
        selected_idx = st.selectbox(
            "Select email",
            range(len(emails)),
            format_func=lambda i: f"{emails[i]['subject'][:80]} — {emails[i]['from'][:40]}",
        )
        if st.button("📝 Summarize This Email", type="primary"):
            em = emails[selected_idx]
            try:
                body = get_email_body(mail, em["id"].encode() if isinstance(em["id"], str) else em["id"])
                email_bodies = [body]
                email_meta = [f"{em['subject']} — {em['from']} ({em['date']})"]
            except Exception as e:
                st.error(f"Could not fetch email body: {e}")
    else:
        st.info("No emails available in this folder.")

elif mode == "🧵 Thread by Subject":
    subject_term = st.text_input("Thread subject keyword", placeholder="e.g. Weekly Report")
    if subject_term and st.button("🔍 Find & Summarize Thread", type="primary"):
        ids = search_emails(mail, folder, f'(SUBJECT "{subject_term}")')
        if ids:
            for eid in ids[:20]:
                try:
                    body = get_email_body(mail, eid)
                    email_bodies.append(body)
                    _, msg_data = mail.fetch(eid, "(RFC822)")
                    import email as email_lib

                    msg = email_lib.message_from_bytes(msg_data[0][1])
                    email_meta.append(f"{msg['subject']} — {msg['date']}")
                except Exception:
                    continue
        if not email_bodies:
            st.warning(f"No emails found with subject containing '{subject_term}'.")
    elif not subject_term:
        st.info("Enter a subject keyword to find emails in a thread.")

elif mode == "📆 Daily/Weekly Digest":
    period = st.selectbox("Period", ["Today", "Last 3 days", "Last 7 days"])
    days_map = {"Today": 1, "Last 3 days": 3, "Last 7 days": 7}
    days = days_map[period]

    if st.button("📊 Generate Digest", type="primary"):
        since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
        ids = search_emails(mail, folder, f"(SINCE {since})")
        if ids:
            st.info(f"Found {len(ids)} emails. Summarizing first 30...")
            for eid in ids[:30]:
                try:
                    body = get_email_body(mail, eid)
                    email_bodies.append(body)
                    _, msg_data = mail.fetch(eid, "(RFC822)")
                    import email as email_lib

                    msg = email_lib.message_from_bytes(msg_data[0][1])
                    email_meta.append(msg["subject"] or "(No Subject)")
                except Exception:
                    continue

# --- Summarize ---
if email_bodies:
    combined_text = "\n\n---\n\n".join(email_bodies)

    if not api_key:
        st.subheader("📄 Extractive Preview (no AI key configured)")
        st.text(combined_text[:500])
        if len(combined_text) > 500:
            st.caption(f"Showing first 500 of {len(combined_text)} characters.")
    else:
        with st.spinner("Summarizing with AI..."):
            try:
                import litellm

                prompt = (
                    "Summarize the following email(s) in 2-3 sentences. "
                    "Focus on action items and key decisions. "
                    "If multiple emails, provide a digest of the key themes.\n\n"
                    f"{combined_text[:8000]}"
                )

                response = litellm.completion(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    api_key=api_key,
                    api_base=api_base,
                    max_tokens=300,
                )
                st.subheader("🤖 AI Summary")
                st.markdown(response.choices[0].message.content)

                st.divider()
                st.caption("📋 Emails included:")
                for meta in email_meta[:5]:
                    st.caption(f"- {meta[:120]}")

            except ImportError:
                st.warning("litellm not installed. Run: `pip install litellm`")
                st.subheader("📄 Fallback Preview")
                st.text(combined_text[:500])
            except Exception as e:
                err = str(e)
                if "429" in err or "rate" in err.lower():
                    st.error("Rate limited. Wait a moment and try again.")
                elif "401" in err or "auth" in err.lower():
                    st.error("Invalid API key. Check your AI_API_KEY.")
                else:
                    st.error(f"AI call failed: {e}")
                    st.subheader("📄 Fallback Preview")
                    st.text(combined_text[:500])
else:
    if not email_bodies and not any(
        btn
        for btn in [
            mode != "📧 Single Email",
        ]
    ):
        st.info("Select an email or date range to summarize.")
