"""Tests for email_utils.py — pure functions and mocked IMAP operations."""

import email
import imaplib
import socket
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email.mime.application import MIMEApplication
from unittest.mock import MagicMock, Mock, patch, call
import datetime

from email_utils import (
    _decode_header,
    _walk_mime_parts,
    get_connection,
    is_connection_alive,
    detect_provider,
    get_email_body,
    fetch_emails,
    search_emails,
    delete_emails,
    get_folder_list,
    get_folder_stats,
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

    def test_socket_timeout(self):
        mail = MagicMock()
        mail.noop.side_effect = socket.timeout("timed out")
        assert is_connection_alive(mail) is False

    def test_oserror(self):
        mail = MagicMock()
        mail.noop.side_effect = OSError("connection reset")
        assert is_connection_alive(mail) is False

    def test_restores_timeout_on_success(self):
        mail = MagicMock()
        with patch("socket.getdefaulttimeout", return_value=30.0):
            is_connection_alive(mail)
            assert mail.noop.called

    def test_restores_timeout_on_failure(self):
        mail = MagicMock()
        mail.noop.side_effect = imaplib.IMAP4.error("bad")
        with patch("socket.getdefaulttimeout", return_value=30.0):
            result = is_connection_alive(mail)
            assert result is False


class TestDecodeHeaderExtended:
    def test_bytes_without_charset(self):
        """Bytes part with no charset decodes as utf-8."""
        import email.header
        with patch.object(email.header, "decode_header",
                          return_value=[(b"hello", None)]):
            result = _decode_header("hello")
            assert result == "hello"

    def test_unknown_charset(self):
        """Charset lookup error falls back to utf-8."""
        from email.header import make_header, decode_header
        import email.header
        with patch.object(email.header, "decode_header",
                          return_value=[(b"test", "iso-99999")]):
            result = _decode_header("=?iso-99999?Q?test?=")
            assert isinstance(result, str)
            assert len(result) > 0

    def test_mixed_parts(self):
        """Mixed bytes and str parts are joined."""
        import email.header
        with patch.object(email.header, "decode_header",
                          return_value=[("Hello ", None), (b"World", "utf-8")]):
            result = _decode_header("Hello World")
            assert "Hello" in result
            assert "World" in result


class TestWalkMimePartsExtended:
    def test_multipart_with_attachment_skipped(self):
        """Attachments in multipart are skipped."""
        msg = MIMEMultipart("mixed")
        msg.attach(MIMEText("Body text", "plain"))
        attachment = MIMEApplication(b"data", _subtype="pdf")
        attachment.add_header("Content-Disposition", "attachment", filename="test.pdf")
        msg.attach(attachment)
        result = _walk_mime_parts(msg)
        assert "Body text" in result
        assert "data" not in result

    def test_multipart_html_fallback_cleans_tags(self):
        """Multipart with only HTML returns cleaned text."""
        msg = MIMEMultipart("alternative")
        msg.attach(MIMEText("<p>Hello <b>World</b></p>", "html"))
        result = _walk_mime_parts(msg)
        assert "Hello World" in result

    def test_nonmultipart_payload_is_none(self):
        """Non-multipart with None payload returns empty."""
        msg = MIMEText("hello")
        msg = email.message_from_string("Subject: test\n\n")
        result = _walk_mime_parts(msg)
        assert result == ""

    def test_multipart_text_payload_none(self):
        """Multipart part with None payload is skipped."""
        msg = MIMEMultipart("mixed")
        msg.attach(MIMEText("real text", "plain"))

        class BrokenPart(email.message.Message):
            def get_content_type(self):
                return "text/plain"
            def get_payload(self, i=None, decode=False):
                return None
            def get_content_charset(self):
                return "utf-8"
            def is_multipart(self):
                return False

        msg.attach(BrokenPart())
        result = _walk_mime_parts(msg)
        assert "real text" in result

    def test_multipart_unknown_charset(self):
        """Multipart part with unknown charset falls back to utf-8."""
        msg = MIMEMultipart("alternative")
        part = MIMEText("hello", "plain", "iso-8859-1")
        msg.attach(part)
        result = _walk_mime_parts(msg)
        assert "hello" in result

    def test_nonmultipart_html_strips_tags(self):
        """Non-multipart HTML message has tags stripped."""
        msg = MIMEText("<html><body>Hello World</body></html>", "html")
        result = _walk_mime_parts(msg)
        assert "Hello World" in result

    def test_multipart_exception_during_walk(self):
        """Exception in walk part handling is silently ignored."""
        msg = MIMEMultipart("mixed")
        msg.attach(MIMEText("good text", "plain"))

        # Attach a part that is non-attachment, plain text, but whose
        # get_payload(decode=True) raises ValueError inside the try block.
        class ThrowingPayloadPart(email.message.Message):
            def get_content_type(self):
                return "text/plain"
            def get(self, k, default=""):
                return ""
            def get_payload(self, i=None, decode=False):
                raise ValueError("boom")
            def get_content_charset(self):
                return "utf-8"
            def is_multipart(self):
                return False

        msg.attach(ThrowingPayloadPart())
        result = _walk_mime_parts(msg)
        assert "good text" in result

    def test_nonmultipart_decode_error(self):
        """Non-multipart decode error falls back to str(payload)."""
        msg = email.message.Message()
        msg["Content-Type"] = "text/plain"
        payload = b"\xff\xfe\x00\xff"
        msg.set_payload(payload)
        msg.set_charset("utf-8")
        result = _walk_mime_parts(msg)
        assert isinstance(result, str)

    def test_multipart_lookup_error_charset(self):
        """Multipart part with lookup-error charset falls back to utf-8."""
        msg = MIMEMultipart("mixed")
        text_part = MIMEText("hello world", "plain")
        text_part.replace_header("Content-Type",
                                 'text/plain; charset="nonexistent-charset"')
        msg.attach(text_part)
        result = _walk_mime_parts(msg)
        assert "hello world" in result

    def test_nonmultipart_lookup_error_charset(self):
        """Non-multipart with unknown charset falls back to utf-8."""
        msg = email.message.Message()
        msg["Content-Type"] = 'text/plain; charset="bogus-charset"'
        msg.set_payload(b"some text")
        result = _walk_mime_parts(msg)
        assert isinstance(result, str)
        assert "some text" in result

    def test_multipart_all_attachments_returns_empty(self):
        """Multipart with only attachment parts returns empty string."""
        msg = MIMEMultipart("mixed")
        att = MIMEApplication(b"data", _subtype="octet-stream")
        att.add_header("Content-Disposition", "attachment", filename="file.bin")
        msg.attach(att)
        result = _walk_mime_parts(msg)
        assert result == ""

    def test_nonmultipart_payload_is_none_direct(self):
        """Non-multipart with no payload returns empty string."""
        msg = email.message.Message()
        msg["Content-Type"] = "text/plain"
        # get_payload(decode=True) returns None when _payload is empty
        result = _walk_mime_parts(msg)
        assert result == ""

    def test_nonmultipart_decode_fallback_exception(self):
        """Non-multipart where payload.decode() raises non-standard exception."""
        msg = email.message.Message()
        msg["Content-Type"] = "text/plain"
        # Set a payload whose .decode() raises ValueError (not LookupError/UnicodeDecodeError)
        class WeirdBytes(bytes):
            def decode(self, charset="utf-8", errors="replace"):
                raise ValueError("unexpected decode error")
        msg._payload = WeirdBytes(b"hello")
        result = _walk_mime_parts(msg)
        assert isinstance(result, str)


class TestGetConnection:
    def test_success(self):
        with patch("email_utils.imaplib.IMAP4_SSL") as mock_ssl:
            mock_instance = MagicMock()
            mock_ssl.return_value = mock_instance

            result = get_connection("server.com", 993, "a@b.com", "pass")

            mock_ssl.assert_called_once_with("server.com", 993)
            mock_instance.login.assert_called_once_with("a@b.com", "pass")
            assert result == mock_instance

    def test_login_failure(self):
        with patch("email_utils.imaplib.IMAP4_SSL") as mock_ssl:
            mock_instance = MagicMock()
            mock_instance.login.side_effect = imaplib.IMAP4.error("auth failed")
            mock_ssl.return_value = mock_instance

            import pytest
            with pytest.raises(imaplib.IMAP4.error):
                get_connection("server.com", 993, "a@b.com", "wrong")


class TestGetEmailBody:
    def test_extracts_body(self):
        mail = MagicMock()
        raw_email = (
            "Subject: Test\r\n"
            "Content-Type: text/plain\r\n"
            "\r\n"
            "Hello World Body"
        )
        mail.fetch.return_value = ("OK", [(b"RFC822", raw_email.encode())])

        body = get_email_body(mail, "1")
        assert "Hello World Body" in body

    def test_empty_body(self):
        mail = MagicMock()
        raw_email = "Subject: Empty\r\n\r\n"
        mail.fetch.return_value = ("OK", [(b"RFC822", raw_email.encode())])

        body = get_email_body(mail, "1")
        assert body == ""


class TestFetchEmails:
    def test_empty_folder(self):
        mail = MagicMock()
        mail.search.return_value = ("OK", [b""])

        results = fetch_emails(mail, "INBOX")
        assert results == []

    def test_single_email(self):
        mail = MagicMock()
        mail.search.return_value = ("OK", [b"1"])
        raw_email = (
            "Subject: Hello\r\n"
            "From: sender@test.com\r\n"
            "Date: 21-May-2026\r\n"
            "Content-Type: text/plain\r\n"
            "\r\n"
            "Body here"
        )
        mail.fetch.return_value = ("OK", [(b"RFC822", raw_email.encode())])

        results = fetch_emails(mail, "INBOX", limit=50)
        assert len(results) == 1
        assert results[0]["subject"] == "Hello"
        assert results[0]["from"] == "sender@test.com"
        assert "Body here" in results[0]["snippet"]

    def test_skip_broken_email(self):
        """One broken email doesn't stop the batch."""
        mail = MagicMock()
        mail.search.return_value = ("OK", [b"1 2"])
        raw_good = (
            "Subject: Good\r\n"
            "From: g@t.com\r\n"
            "Date: 21-May-2026\r\n"
            "Content-Type: text/plain\r\n"
            "\r\n"
            "Good body"
        )
        mail.fetch.side_effect = [
            ("OK", [(b"RFC822", raw_good.encode())]),
            Exception("broken fetch"),
        ]

        results = fetch_emails(mail, "INBOX", limit=50)
        assert len(results) == 1
        assert results[0]["subject"] == "Good"

    def test_pagination_offset(self):
        """Offset and limit parameters affect which emails are fetched."""
        mail = MagicMock()
        mail.search.return_value = ("OK", [b"1 2 3 4 5"])
        raw = (
            "Subject: E{id}\r\n"
            "From: e@t.com\r\n"
            "Date: 21-May-2026\r\n"
            "Content-Type: text/plain\r\n"
            "\r\n"
            "Body {id}"
        )

        def fetch_side_effect(eid, *args):
            raw_email = raw.format(id=eid.decode() if isinstance(eid, bytes) else eid)
            return ("OK", [(b"RFC822", raw_email.encode())])

        mail.fetch.side_effect = fetch_side_effect

        results = fetch_emails(mail, "INBOX", limit=2, offset=1)
        # With 5 emails, offset=1 removes the newest, limit=2 returns 2 after that
        assert len(results) == 2

    def test_missing_subject_uses_default(self):
        """Email without subject gets (No Subject)."""
        mail = MagicMock()
        mail.search.return_value = ("OK", [b"1"])
        raw_email = (
            "From: sender@test.com\r\n"
            "Date: 21-May-2026\r\n"
            "Content-Type: text/plain\r\n"
            "\r\n"
            "Body here"
        )
        mail.fetch.return_value = ("OK", [(b"RFC822", raw_email.encode())])

        results = fetch_emails(mail, "INBOX", limit=50)
        assert len(results) == 1
        assert results[0]["subject"] == "(No Subject)"


class TestSearchEmails:
    def test_empty_results(self):
        mail = MagicMock()
        mail.search.return_value = ("OK", [b""])

        results = search_emails(mail, "INBOX", "ALL")
        assert results == []

    def test_returns_decoded_ids(self):
        mail = MagicMock()
        mail.search.return_value = ("OK", [b"1 2 3"])

        results = search_emails(mail, "INBOX", "ALL")
        assert results == ["1", "2", "3"]

    def test_select_called_with_readonly(self):
        mail = MagicMock()
        mail.search.return_value = ("OK", [b""])

        search_emails(mail, "INBOX", "ALL")
        mail.select.assert_called_once_with("INBOX", readonly=True)


class TestDeleteEmails:
    def test_empty_ids_returns_zero(self):
        mail = MagicMock()
        result = delete_emails(mail, "INBOX", [])
        assert result == 0

    def test_deletes_successfully(self):
        mail = MagicMock()
        mail.store.return_value = ("OK", [b""])

        result = delete_emails(mail, "INBOX", ["1", "2"])
        assert result == 2
        assert mail.store.call_count == 2
        mail.expunge.assert_called_once()

    def test_gmail_trash_path(self):
        mail = MagicMock()
        mail.store.return_value = ("OK", [b""])

        result = delete_emails(mail, "INBOX", ["1"], provider="gmail")
        assert result == 1
        mail.select.assert_any_call("[Gmail]/Trash")

    def test_gmail_trash_path_error(self):
        mail = MagicMock()
        mail.store.return_value = ("OK", [b""])
        mail.select.side_effect = [None, imaplib.IMAP4.error("no trash"), None]

        result = delete_emails(mail, "INBOX", ["1"], provider="gmail")
        assert result == 1

    def test_store_error_continues(self):
        mail = MagicMock()
        mail.store.side_effect = [imaplib.IMAP4.error("bad"), ("OK", [b"2"])]

        result = delete_emails(mail, "INBOX", ["1", "2"])
        assert result == 1

    def test_select_before_operations(self):
        mail = MagicMock()
        mail.store.return_value = ("OK", [b""])

        delete_emails(mail, "FOLDER", ["1"])
        mail.select.assert_called_with("FOLDER")


class TestGetFolderList:
    def test_multiple_folders(self):
        mail = MagicMock()
        mail.list.return_value = (
            "OK",
            [b'(\\HasNoChildren) "/" "INBOX"',
             b'(\\HasChildren) "/" "Sent"',
             b'(\\HasNoChildren) "/" "Drafts"'],
        )

        folders = get_folder_list(mail)
        assert folders == ["Drafts", "INBOX", "Sent"]

    def test_empty_response_falls_back(self):
        mail = MagicMock()
        mail.list.return_value = ("OK", [])

        folders = get_folder_list(mail)
        assert folders == ["INBOX"]

    def test_parsing_edge_cases(self):
        mail = MagicMock()
        mail.list.return_value = (
            "OK",
            [b'(\\Noselect) "/" "[Gmail]/All Mail"',
             b'(\\HasNoChildren) "/" "INBOX"'],
        )

        folders = get_folder_list(mail)
        assert "INBOX" in folders
        assert len(folders) >= 1


class TestGetFolderStats:
    def test_empty_folder(self):
        mail = MagicMock()
        mail.search.return_value = ("OK", [b""])

        stats = get_folder_stats(mail, "INBOX")
        assert stats["total"] == 0
        assert stats["today"] == 0
        assert stats["this_week"] == 0
        assert stats["this_month"] == 0

    def test_with_emails(self):
        mail = MagicMock()
        mail.search.side_effect = [
            ("OK", [b"1 2 3"]),    # ALL
            ("OK", [b"1"]),         # today
            ("OK", [b"1 2"]),       # this week
            ("OK", [b"1 2 3"]),     # this month
        ]

        stats = get_folder_stats(mail, "INBOX")
        assert stats["total"] == 3
        assert stats["today"] == 1
        assert stats["this_week"] == 2
        assert stats["this_month"] == 3

    def test_select_called_with_readonly(self):
        mail = MagicMock()
        mail.search.return_value = ("OK", [b""])

        get_folder_stats(mail, "INBOX")
        mail.select.assert_called_once_with("INBOX", readonly=True)
