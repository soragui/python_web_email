# Changelog

## [0.1.0.0] - 2026-05-21

### Added
- Multi-page Streamlit email client with IMAP connectivity
- Inbox viewer with folder navigation, pagination, and search
- Email deletion with date range, sender filter, and dry-run safety mode
- AI-powered email summarization (single email, thread, or daily/weekly digest) via litellm
- Inbox statistics dashboard with volume charts and top senders (plotly)
- SQLite metadata cache for fast statistics queries
- Gmail auto-detection via IMAP CAPABILITY check
- pytest test suite with 87 tests covering email_utils and db modules
