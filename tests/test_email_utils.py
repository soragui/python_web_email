"""Tests for email_utils.py — pure functions and mocked IMAP operations."""

import email
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from unittest.mock import MagicMock, patch
import imaplib

from email_utils import (
    _decode_header,
    _walk_mime_parts,
    get_connection,
    is_connection_alive,
    detect_provider,
)


class TestDecodeHeader:
    def test_plain_ascii(self):
        result = _decode_header("Hello World")
        assert result == "Hello World"

    def test_none_value(self):
        result = _decode_header(None)
        assert result == ""

    def test_encoded_utf8(self):
        header = "=?utf-8?b?w6Rjw7ZybsOk?="
        result = _decode_header(header)
        assert len(result) > 0


class TestWalkMimeParts:
    def test_plain_text(self):
        msg = MIMEText("Hello, this is a test email.")
        msg["Subject"] = "Test"
        result = _walk_mime_parts(msg)
        assert "Hello, this is a test email." in result

    def test_multipart_prefers_plain(self):
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText("Plain text version", "plain"))
        msg.attach(MIMEText("<html><body>HTML version</body></html>", "html"))
        result = _walk_mime_parts(msg)
        assert "Plain text version" in result

    def test_html_fallback(self):
        msg = MIMEText("<html><body>HTML only content</body></html>", "html")
        result = _walk_mime_parts(msg)
        assert "HTML only content" in result

    def test_empty_message(self):
        msg = MIMEText("")
        result = _walk_mime_parts(msg)
        assert result == ""


class TestDetectProvider:
    def test_gmail_capability(self):
        mail = MagicMock()
        mail.capability.return_value = ("OK", [b"IMAP4rev1 X-GM-EXT-1 UNSELECT"])
        assert detect_provider(mail) == "gmail"

    def test_generic_capability(self):
        mail = MagicMock()
        mail.capability.return_value = ("OK", [b"IMAP4rev1 UNSELECT IDLE"])
        assert detect_provider(mail) == "generic"


class TestConnectionAlive:
    def test_alive(self):
        mail = MagicMock()
        mail.noop.return_value = ("OK", [b""])
        assert is_connection_alive(mail) is True

    def test_dead_connection(self):
        mail = MagicMock()
        mail.noop.side_effect = imaplib.IMAP4.abort("connection lost")
        assert is_connection_alive(mail) is False
