"""IMAP email client utilities. Pure functions, no Streamlit imports."""

import imaplib
import email
import socket
from email.header import decode_header
from datetime import datetime
from typing import Optional


def get_connection(server: str, port: int, email_addr: str, password: str) -> imaplib.IMAP4_SSL:
    """Create and authenticate a new IMAP SSL connection."""
    mail = imaplib.IMAP4_SSL(server, port)
    mail.login(email_addr, password)
    return mail


def is_connection_alive(mail: imaplib.IMAP4_SSL) -> bool:
    """Check if the IMAP connection is still alive (2-second timeout on noop)."""
    try:
        old_timeout = socket.getdefaulttimeout()
        socket.setdefaulttimeout(2)
        mail.noop()
        socket.setdefaulttimeout(old_timeout)
        return True
    except (imaplib.IMAP4.abort, imaplib.IMAP4.error, socket.timeout, OSError):
        return False
    finally:
        socket.setdefaulttimeout(old_timeout)


def _decode_header(value) -> str:
    """Decode an email header value, handling encoded words."""
    if value is None:
        return ""
    parts = decode_header(str(value))
    result = []
    for part, charset in parts:
        if isinstance(part, bytes):
            try:
                result.append(part.decode(charset or "utf-8", errors="replace"))
            except (LookupError, UnicodeDecodeError):
                result.append(part.decode("utf-8", errors="replace"))
        else:
            result.append(str(part))
    return " ".join(result)


def _walk_mime_parts(msg) -> str:
    """Walk a MIME tree and extract plain text, falling back to HTML stripping."""
    import re

    if msg.is_multipart():
        text_parts = []
        html_parts = []
        for part in msg.walk():
            content_type = part.get_content_type()
            disposition = str(part.get("Content-Disposition", ""))
            if "attachment" in disposition:
                continue
            try:
                payload = part.get_payload(decode=True)
                if payload is None:
                    continue
                charset = part.get_content_charset() or "utf-8"
                try:
                    body = payload.decode(charset, errors="replace")
                except (LookupError, UnicodeDecodeError):
                    body = payload.decode("utf-8", errors="replace")
                if content_type == "text/plain":
                    text_parts.append(body)
                elif content_type == "text/html":
                    html_parts.append(body)
            except Exception:
                continue

        if text_parts:
            return "\n\n".join(text_parts)
        if html_parts:
            combined = "\n".join(html_parts)
            clean = re.compile(r"<[^>]+>")
            return clean.sub("", combined).strip()
        return ""

    content_type = msg.get_content_type()
    payload = msg.get_payload(decode=True)
    if payload is None:
        return ""
    try:
        charset = msg.get_content_charset() or "utf-8"
        try:
            body = payload.decode(charset, errors="replace")
        except (LookupError, UnicodeDecodeError):
            body = payload.decode("utf-8", errors="replace")
    except Exception:
        body = str(payload)

    if content_type == "text/html":
        import re

        clean = re.compile(r"<[^>]+>")
        return clean.sub("", body).strip()
    return body


def get_email_body(mail: imaplib.IMAP4_SSL, email_id: str) -> str:
    """Extract plain-text body from an email by its IMAP ID."""
    _, msg_data = mail.fetch(email_id, "(RFC822)")
    msg = email.message_from_bytes(msg_data[0][1])
    return _walk_mime_parts(msg)


def fetch_emails(
    mail: imaplib.IMAP4_SSL,
    folder: str,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    """Fetch email metadata from a folder. Returns list of dicts with id, subject, from, date, snippet."""
    mail.select(folder, readonly=True)
    _, data = mail.search(None, "ALL")
    email_ids = data[0].split()

    if not email_ids:
        return []

    start = max(0, len(email_ids) - offset - limit)
    end = len(email_ids) - offset
    email_ids = email_ids[start:end]
    email_ids.reverse()

    results = []
    for num in email_ids:
        try:
            _, msg_data = mail.fetch(num, "(RFC822)")
            msg = email.message_from_bytes(msg_data[0][1])
            subject = _decode_header(msg["subject"]) or "(No Subject)"
            from_addr = _decode_header(msg["from"]) or "Unknown"
            date_str = _decode_header(msg["date"]) or "Unknown"

            body_preview = _walk_mime_parts(msg)[:200]

            results.append(
                {
                    "id": num.decode() if isinstance(num, bytes) else num,
                    "subject": subject,
                    "from": from_addr,
                    "date": date_str,
                    "snippet": body_preview,
                }
            )
        except Exception:
            continue

    return results


def search_emails(mail: imaplib.IMAP4_SSL, folder: str, criteria: str) -> list[str]:
    """Search emails using IMAP SEARCH criteria (SERVER-SIDE)."""
    mail.select(folder, readonly=True)
    _, data = mail.search(None, criteria)
    email_ids = data[0].split()
    if not email_ids:
        return []
    return [eid.decode() if isinstance(eid, bytes) else eid for eid in email_ids]


def detect_provider(mail: imaplib.IMAP4_SSL) -> str:
    """Detect email provider from IMAP CAPABILITY response."""
    _, caps_data = mail.capability()
    caps = caps_data[0].decode() if isinstance(caps_data[0], bytes) else str(caps_data[0])
    if "X-GM-EXT-1" in caps or "Gimap" in caps:
        return "gmail"
    return "generic"


def delete_emails(
    mail: imaplib.IMAP4_SSL,
    folder: str,
    email_ids: list[str],
    provider: str = "generic",
) -> int:
    """Delete emails from a folder. Returns count of deleted emails."""
    if not email_ids:
        return 0

    mail.select(folder)

    if provider == "gmail":
        try:
            mail.select("[Gmail]/Trash")
        except imaplib.IMAP4.error:
            pass
        mail.select(folder)

    deleted = 0
    for eid in email_ids:
        try:
            mail.store(eid, "+FLAGS", "\\Deleted")
            deleted += 1
        except imaplib.IMAP4.error:
            continue

    mail.expunge()
    return deleted


def get_folder_list(mail: imaplib.IMAP4_SSL) -> list[str]:
    """Get list of available IMAP folders."""
    import re

    _, folders = mail.list()
    result = []
    for f in folders:
        decoded = f.decode(errors="replace") if isinstance(f, bytes) else str(f)
        # IMAP LIST returns: (flags) "separator" "folder name"
        # Extract the last double-quoted string
        match = re.findall(r'"(.*?)"', decoded)
        if match:
            name = match[-1]
            if name:
                result.append(name)
    return sorted(result) if result else ["INBOX"]


def get_folder_stats(mail: imaplib.IMAP4_SSL, folder: str) -> dict:
    """Get email counts for a folder: total, today, this week."""
    from datetime import timedelta

    mail.select(folder, readonly=True)
    _, data = mail.search(None, "ALL")
    total = len(data[0].split()) if data[0] else 0

    today = datetime.now()
    today_str = today.strftime("%d-%b-%Y")
    week_ago = (today - timedelta(days=7)).strftime("%d-%b-%Y")
    month_ago = (today - timedelta(days=30)).strftime("%d-%b-%Y")

    def _count(criteria):
        _, d = mail.search(None, criteria)
        return len(d[0].split()) if d[0] else 0

    return {
        "total": total,
        "today": _count(f"(SINCE {today_str})"),
        "this_week": _count(f"(SINCE {week_ago})"),
        "this_month": _count(f"(SINCE {month_ago})"),
    }
