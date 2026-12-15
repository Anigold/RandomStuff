# WorkBot Gmail handler

Use Python 3.10+ in the same environment as WorkBot. From WorkBot/main run
`python -m pip install -r ../../requirements.txt`. Run `python -m unittest discover -s backend/tests/adapters/emailer -p test_gmail_handler.py -v` for offline tests.

## One-time setup

1. Follow Google's [Python quickstart](https://developers.google.com/workspace/gmail/api/quickstart/python) through enabling Gmail API, configuring OAuth consent and creating a Desktop app client. For an external app in testing, add your account as a test user.
2. From `WorkBot/main`, create `config/secrets/google/` and save the OAuth desktop client as `credentials.json` there. Each worktree has its own ignored secrets directory. Restrict access to your OS account. If upgrading from the earlier PR version, copy only `~/.workbot/gmail/credentials.json` here and authorize again. The old token is left untouched.
3. Run `python -m backend.adapters.emailer.gmail_handler` on a machine with a browser and authorize the intended mailbox. The script stores `gmail_read_token.json` alongside credentials.json and checks inbox access. Read-only access covers the whole mailbox. Filters limit queries only.
4. Use the same OS account for subsequent runs. The client refreshes expired access tokens when possible. If authorization expires or is revoked, rerun step 3. No credentials are included.

## Vendor mail example

Run from WorkBot/main. The existing send-only GmailService keeps its own token and scopes. Keep one client for the job.

```python
from backend.adapters.emailer.gmail_handler import GmailHandler

gmail = GmailHandler.connect()
for mail in gmail.search(subject="Invoice", unread_only=True, limit=5):
    print(mail.sender, mail.subject)

for mail in gmail.watch(sender="orders@example.org", interval=30, timeout=600):
    print(mail.id, mail.subject)
```

Search uses Gmail phrase matching. Results expose id, sender, subject, unread, text and html.
Missing body variants are empty strings. Treat HTML as untrusted. Reading leaves messages unread if they were unread.

Watch skips the initial set and checks the first 100 matching inbox IDs each poll.
Messages entering the filter can appear even if older. Deduplication lasts one run.
High volume can cause misses. Timeout controls polling, and in-flight API calls can extend runtime.
API errors propagate to the caller. No Craftable integration is included.
