# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

A Streamlit web app that connects to an IMAP server, previews emails in a user-specified date range, and optionally deletes them. Built for bulk email cleanup with a dry-run safety mechanism.

## Commands

```bash
# Run the app
streamlit run stre_email_cleaner.py
```

No tests, linters, or build steps are configured.

## Architecture

Single-file Streamlit app (`stre_email_cleaner.py`):

- **Sidebar** — IMAP connection settings (email, password, server, port, folder)
- **Main area** — date range pickers, dry-run toggle, preview button, delete button
- **Session state** — persists `email_ids` and `preview_done` flag across Streamlit reruns
- **`connect_and_search()`** — connects via `imaplib.IMAP4_SSL`, authenticates, selects folder, searches with `SINCE`/`BEFORE` IMAP criteria
- **Preview flow** — fetches RFC822 messages for the first 30 results and displays subject + date
- **Delete flow** — iterates over email IDs, marks each with `\Deleted` flag, then calls `expunge()` to permanently remove. Requires preview confirmation or a manual override checkbox.

Key behaviors to preserve:
- Dry-run is **on by default** for safety
- Delete button is **disabled** while dry-run is checked
- Preview must be run before delete (or the user must explicitly override)
- A `time.sleep(0.05)` per email keeps the progress bar rendering smooth
