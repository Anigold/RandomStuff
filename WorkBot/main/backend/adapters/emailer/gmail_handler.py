"""Read-only Gmail client for WorkBot. Python 3.10+."""
import base64
import os
import time
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.infra.paths import GOOGLE_CREDENTIALS_DIR, GOOGLE_CREDENTIALS, GMAIL_READ_TOKEN
from backend.infra.logger import Logger

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


@dataclass(frozen=True)
class Message:
    id: str
    sender: str
    subject: str
    unread: bool
    text: str = field(repr=False)
    html: str = field(repr=False)


def parse_message(data):
    raw = data["raw"]
    msg = BytesParser(policy=policy.default).parsebytes(
        base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    )

    def body(kind):
        part = msg.get_body(preferencelist=(kind,))
        return part.get_content() if part is not None else ""

    return Message(data["id"], str(msg.get("From", "")), str(msg.get("Subject", "")),
                   "UNREAD" in data.get("labelIds", []), body("plain"), body("html"))


@Logger.attach_logger
class GmailHandler:
    def __init__(self, service):
        self.messages = service.users().messages()
        self.logger.info("Read-only Gmail client initialized.")

    @classmethod
    def connect(cls, directory=GOOGLE_CREDENTIALS_DIR, *, interactive=False):
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        directory = Path(directory).expanduser()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        token = directory / GMAIL_READ_TOKEN.name
        if interactive:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(directory / GOOGLE_CREDENTIALS.name), SCOPES
            )
            creds = flow.run_local_server(host="127.0.0.1", port=0, prompt="consent")
        else:
            if not token.exists():
                raise RuntimeError("Run python -m backend.adapters.emailer.gmail_handler to authorize Gmail first.")
            creds = Credentials.from_authorized_user_file(str(token), SCOPES)
            if not creds.valid:
                creds.refresh(Request())

        with NamedTemporaryFile(mode="w", dir=directory, delete=False) as tmp:
            tmp.write(creds.to_json())
        os.replace(tmp.name, token)
        return cls(build("gmail", "v1", credentials=creds, cache_discovery=False))

    def _ids(self, sender, subject, unread_only, limit):
        if limit < 1:
            raise ValueError("limit must be positive")
        terms = []
        for name, value in (("from", sender), ("subject", subject)):
            if value:
                if any(ch in value for ch in '"\r\n'):
                    raise ValueError("Invalid search term")
                terms.append(f'{name}:"{value}"')
        labels = ["INBOX", "UNREAD"] if unread_only else ["INBOX"]
        page = None
        while limit:
            result = self.messages.list(
                userId="me", q=" ".join(terms), labelIds=labels,
                maxResults=min(limit, 500), pageToken=page
            ).execute(num_retries=2)
            for item in result.get("messages", []):
                yield item["id"]
                limit -= 1
                if not limit:
                    return
            page = result.get("nextPageToken")
            if not page:
                return

    def read(self, message_id):
        data = self.messages.get(userId="me", id=message_id, format="raw").execute(num_retries=2)
        return parse_message(data)

    def search(self, *, sender="", subject="", unread_only=False, limit=10):
        messages = [self.read(mid) for mid in self._ids(sender, subject, unread_only, limit)]
        self.logger.info("Retrieved %d Gmail messages.", len(messages))
        return messages

    def watch(self, *, sender="", subject="", unread_only=False, interval=30, timeout=600):
        """Yield newly matching messages during a bounded polling session."""
        if interval < 1 or timeout <= 0:
            raise ValueError("Use interval >= 1 and timeout > 0")
        def snapshot():
            return list(self._ids(sender, subject, unread_only, 100))
        seen = set(snapshot())
        end = time.monotonic() + timeout
        while (remaining := end - time.monotonic()) > 0:
            time.sleep(min(interval, remaining))
            for mid in reversed(snapshot()):
                if mid not in seen:
                    seen.add(mid)
                    yield self.read(mid)
        self.logger.info("Gmail polling window ended.")


if __name__ == "__main__":
    client = GmailHandler.connect(interactive=True)
    list(client._ids("", "", False, 1))
    print("Gmail inbox access verified.")
