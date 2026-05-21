"""Email Client — Streamlit entry point with sidebar and session state."""

import streamlit as st
import os

try:
    import tomllib
except ImportError:
    import tomli as tomllib

from email_utils import get_connection, is_connection_alive, detect_provider

st.set_page_config(page_title="Email Client", page_icon="📧", layout="wide")

st.title("📧 Email Client")
st.markdown("IMAP email client with inbox, delete, AI summaries, and statistics")

# --- Load config ---
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.toml")


def load_config() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "rb") as f:
            return tomllib.load(f).get("default", {})
    return {}


config = load_config()

# --- Sidebar: Connection Settings ---
with st.sidebar:
    st.header("🔌 Connection")

    server = st.text_input("IMAP Server", value=config.get("imap_server", ""))
    port = st.number_input("Port", value=config.get("imap_port", 993), step=1)
    email_addr = st.text_input("Email", value=config.get("imap_email", ""))

    password = st.text_input(
        "Password",
        type="password",
        value=os.environ.get("IMAP_PASSWORD", ""),
        help="Set IMAP_PASSWORD env var or enter here. Never written to disk.",
    )

    if st.button("🔗 Connect", use_container_width=True):
        if not password:
            st.error("Password is required")
        else:
            try:
                with st.spinner("Connecting..."):
                    mail = get_connection(server, port, email_addr, password)
                    provider = detect_provider(mail)
                    st.session_state.email_client = mail
                    st.session_state.connected = True
                    st.session_state.provider = provider
                    st.session_state.credentials = {
                        "server": server,
                        "port": port,
                        "email": email_addr,
                        "password": password,
                    }
                    st.success(f"Connected! Provider: {provider}")
            except Exception as e:
                st.error(f"Connection failed: {e}")

    if st.session_state.get("connected"):
        st.success(f"✅ Connected as **{st.session_state.credentials['email']}**")
        if st.button("🔌 Disconnect"):
            try:
                st.session_state.email_client.logout()
            except Exception:
                pass
            st.session_state.connected = False
            st.session_state.email_client = None
            st.rerun()

# --- Initialize session state ---
defaults = {
    "email_client": None,
    "connected": False,
    "provider": "generic",
    "credentials": {},
    "current_folder": "INBOX",
}
for key, val in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = val

# --- Connection check for each page ---
if not st.session_state.get("connected"):
    st.info("👈 Enter your IMAP credentials in the sidebar to get started.")
    st.stop()

# Reconnection check (EAFP — catch stale connections on use, not here)
mail = st.session_state.email_client
try:
    alive = is_connection_alive(mail)
except Exception:
    try:
        creds = st.session_state.credentials
        mail = get_connection(
            creds["server"], creds["port"], creds["email"], creds["password"]
        )
        st.session_state.email_client = mail
        st.session_state.provider = detect_provider(mail)
    except Exception as e:
        st.error(f"Reconnection failed: {e}. Re-enter credentials in the sidebar.")
        st.session_state.connected = False
        st.stop()
