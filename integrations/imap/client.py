import email
import imaplib
import ssl
from email.header import decode_header
from datetime import timezone
from email.utils import parsedate_to_datetime


class ImapIngestionClient:
    """Konektor IMAP terenkripsi TLS untuk penyerapan email non-Gmail atau server internal."""

    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        secret: str,
        use_oauth2: bool = False,
    ):
        self.host = host
        self.port = port
        self.username = username
        self.secret = secret
        self.use_oauth2 = use_oauth2

    def _connect(self) -> imaplib.IMAP4_SSL:
        context = ssl.create_default_context()
        mail = imaplib.IMAP4_SSL(self.host, self.port, ssl_context=context)
        if self.use_oauth2:
            auth_string = f"user={self.username}\x01auth=Bearer {self.secret}\x01\x01".encode()
            mail.authenticate("XOAUTH2", lambda _: auth_string)
        else:
            mail.login(self.username, self.secret)
        return mail

    def test_connection(self) -> bool:
        """Menguji validitas host, port, dan kredensial IMAP sebelum disimpan ke database."""
        mail = self._connect()
        mail.logout()
        return True

    def fetch_unread_messages(self, folder: str = "INBOX", limit: int = 15) -> list[dict]:
        """Mengambil pesan yang belum dibaca (UNSEEN) dari folder tujuan."""
        mail = self._connect()
        messages = []
        try:
            mail.select(folder, readonly=True)
            status, data = mail.search(None, "UNSEEN")
            if status != "OK" or not data or not data[0]:
                return []

            msg_ids = data[0].split()[-limit:]
            for num in msg_ids:
                _, msg_data = mail.fetch(num, "(RFC822)")
                if not msg_data or not msg_data[0]:
                    continue
                raw_email = msg_data[0][1]
                msg = email.message_from_bytes(raw_email)

                subject = self._decode_mime_header(msg.get("Subject", "(No Subject)"))
                sender = self._decode_mime_header(msg.get("From", ""))
                body = self._extract_text_body(msg)

                raw_date = msg.get("Date")
                email_received_at = None
                if raw_date:
                    try:
                        email_received_at = parsedate_to_datetime(raw_date).astimezone(timezone.utc)
                    except Exception:
                        pass

                messages.append(
                    {
                        "external_id": msg.get("Message-ID", num.decode()),
                        "subject": subject,
                        "sender": sender,
                        "body": body,
                        "email_received_at": email_received_at,
                    }
                )
        finally:
            mail.logout()
        return messages

    @staticmethod
    def _decode_mime_header(raw_value: str) -> str:
        if not raw_value:
            return ""
        decoded_parts = []
        for part, encoding in decode_header(raw_value):
            if isinstance(part, bytes):
                decoded_parts.append(part.decode(encoding or "utf-8", errors="ignore"))
            else:
                decoded_parts.append(part)
        return "".join(decoded_parts)

    @staticmethod
    def _extract_text_body(msg: email.message.Message) -> str:
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain" and "attachment" not in str(
                    part.get("Content-Disposition", "")
                ):
                    payload = part.get_payload(decode=True)
                    if payload:
                        return payload.decode(part.get_content_charset() or "utf-8", errors="ignore")
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                return payload.decode(msg.get_content_charset() or "utf-8", errors="ignore")
        return ""