import base64
import unittest
from email.message import EmailMessage
from unittest.mock import MagicMock, patch
from google.auth.credentials import AnonymousCredentials
from googleapiclient.discovery import build
from backend.adapters.emailer.gmail_handler import GmailHandler, parse_message


class Tests(unittest.TestCase):
    def setUp(self):
        logger = patch("backend.infra.logger.Logger.get_logger")
        logger.start()
        self.addCleanup(logger.stop)
        self.client = GmailHandler(MagicMock())
        self.api = self.client.messages
        self.pages = self.api.list.return_value.execute
        self.mail = EmailMessage()
        self.mail["Subject"] = "Café order"
        self.mail.set_content("Bread")
        self.mail.add_alternative("<b>Bread</b>", subtype="html")
        self.mail.add_attachment("Private", filename="notes.txt")
        self.data = dict(id="new", labelIds=["UNREAD"],
                         raw=base64.urlsafe_b64encode(self.mail.as_bytes()).decode().rstrip("="))
        self.api.get.return_value.execute.return_value = self.data

    def test_missing_token_does_not_launch_browser(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory, self.assertRaisesRegex(RuntimeError, "authorize"):
            GmailHandler.connect(directory)

    def test_reader_uses_worktree_secrets(self):
        from backend.infra.paths import BASE_DIR, GOOGLE_CREDENTIALS, GMAIL_READ_TOKEN
        from inspect import signature
        folder = BASE_DIR / "config" / "secrets" / "google"
        self.assertEqual(signature(GmailHandler.connect).parameters["directory"].default, folder)
        self.assertEqual(GOOGLE_CREDENTIALS, folder / "credentials.json")
        self.assertEqual(GMAIL_READ_TOKEN, folder / "gmail_read_token.json")

    def test_body(self):
        m = parse_message(self.data)
        self.assertEqual(m.subject, "Café order")
        self.assertEqual(m.text.strip(), "Bread")
        self.assertEqual(m.html.strip(), "<b>Bread</b>")
        self.assertTrue(m.unread)

    def test_filters(self):
        self.pages.side_effect = [{"nextPageToken":"p"}, {"messages":[{"id":"new"}]}]
        self.assertEqual(len(self.client.search(sender="a@example.org", subject="order",
                                               unread_only=True)), 1)
        args = self.api.list.call_args.kwargs
        self.assertEqual(args["labelIds"], ["INBOX", "UNREAD"])
        self.assertEqual(args["pageToken"], "p")
        self.assertEqual(args["q"], 'from:"a@example.org" subject:"order"')

    @patch("backend.adapters.emailer.gmail_handler.time.sleep")
    @patch("backend.adapters.emailer.gmail_handler.time.monotonic", side_effect=[0, 0, 1, 2])
    def test_watch(self, clock, sleep):
        old = {"id":"old"}
        current = {"messages":[{"id":"new"}, old]}
        self.pages.side_effect = [{"messages":[old]}, current, current]
        self.assertEqual([m.id for m in self.client.watch(interval=1, timeout=2)], ["new"])
        self.api.get.assert_called_once_with(userId="me", id="new", format="raw")

    def test_api_schema(self):
        service = build("gmail", "v1", credentials=AnonymousCredentials(), static_discovery=True)
        client = GmailHandler(service)
        with patch("googleapiclient.http.HttpRequest.execute", return_value={}) as execute:
            self.assertEqual(client.search(), [])
            execute.assert_called_once()


if __name__ == "__main__":
    unittest.main()
