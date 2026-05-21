import streamlit as st
import imaplib
import email
from datetime import datetime
from tqdm import tqdm
import time

st.set_page_config(page_title="Email Cleaner", page_icon="🗑️", layout="centered")

st.title("🗑️ Email Range Deleter")
st.markdown("Delete emails in a specific date range safely")

# Sidebar - Connection Settings
with st.sidebar:
    st.header("Connection Settings")
    email_address = st.text_input("Email Address", value="soragui@nativeng.org")
    password = st.text_input("Password", type="password")
    server = st.text_input("IMAP Server", value="mail.nativeng.org")
    port = st.number_input("Port", value=993)
    
    folder = st.selectbox("Folder", 
                         ["INBOX", "Sent", "Trash", "Junk", "Drafts"], 
                         index=0)

# Main Area
col1, col2 = st.columns(2)
with col1:
    start_date = st.date_input("Start Date", datetime(2025, 1, 1).date())
with col2:
    end_date = st.date_input("End Date", datetime.now().date())

dry_run = st.checkbox("Dry Run (Preview Only)", value=True, 
                     help="If checked, no emails will be deleted")

preview = st.button("🔍 Preview Emails", type="secondary")
delete_btn = st.button("🗑️ Delete Emails", type="primary", disabled=dry_run)

# Session state to store results
if 'email_ids' not in st.session_state:
    st.session_state.email_ids = []
if 'preview_done' not in st.session_state:
    st.session_state.preview_done = False

def connect_and_search():
    if not password:
        st.error("Please enter your password")
        return None
    
    try:
        with st.spinner("Connecting to server..."):
            mail = imaplib.IMAP4_SSL(server, port)
            mail.login(email_address, password)
            mail.select(folder)
            
            # Date format for IMAP
            start_str = start_date.strftime("%d-%b-%Y")
            end_str = end_date.strftime("%d-%b-%Y")
            
            _, data = mail.search(None, f'(SINCE {start_str} BEFORE {end_str})')
            email_ids = data[0].split()
            
            st.success(f"Found **{len(email_ids)}** emails between {start_date} and {end_date}")
            return mail, email_ids
            
    except Exception as e:
        st.error(f"Connection failed: {e}")
        return None, None

# ====================== PREVIEW ======================
if preview:
    mail, email_ids = connect_and_search()
    if email_ids:
        st.session_state.email_ids = email_ids
        st.session_state.preview_done = True
        
        st.subheader("📋 Preview (First 30 emails)")
        preview_container = st.container()
        
        with preview_container:
            for num in email_ids[:30]:
                try:
                    _, msg_data = mail.fetch(num, '(RFC822)')
                    msg = email.message_from_bytes(msg_data[0][1])
                    subject = msg["subject"] or "(No Subject)"
                    date_str = msg["Date"] or "Unknown"
                    st.write(f"**{date_str[:20]}** | {subject[:90]}")
                except:
                    pass
        
        mail.logout()

# ====================== DELETE ======================
if delete_btn and not dry_run:
    if not st.session_state.email_ids and not st.checkbox("I didn't preview. Continue anyway?"):
        st.warning("Please preview first or check the box")
    else:
        mail, email_ids = connect_and_search()
        if email_ids:
            progress_bar = st.progress(0)
            status_text = st.empty()
            deleted_count = 0
            
            for i, num in enumerate(tqdm(email_ids)):
                try:
                    status_text.text(f"Processing email {i+1}/{len(email_ids)}")
                    progress_bar.progress((i + 1) / len(email_ids))
                    
                    if not dry_run:
                        mail.store(num, '+FLAGS', '\\Deleted')
                    deleted_count += 1
                    
                    time.sleep(0.05)  # Small delay to show progress smoothly
                    
                except:
                    pass
            
            if not dry_run:
                with st.spinner("Permanently deleting emails..."):
                    mail.expunge()
            
            st.success(f"✅ **{deleted_count}** emails successfully deleted!")
            progress_bar.progress(1.0)
            mail.logout()

st.caption("⚠️ Always test with **Dry Run** enabled first!")
