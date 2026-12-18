"""
Gmail and WhatsApp helpers (owner: Member 3).

The parts that need the internet (OAuth login, the real HTTP call) are wired
by hand in Level 7 - see the guide. Everything here is plain Python, so the tests
need no accounts and no network.
"""
import base64
import time
from email.message import EmailMessage


# ----- Level 7a: Gmail ------------------------------------------------------
def _b64decode(data):
    """GIVEN. Gmail sends body data as base64url without padding."""
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")

def parse_gmail_message(msg):
    payload = msg.get("payload", {})

    headers = {
        h["name"].lower(): h["value"]
        for h in payload.get("headers", [])
    }

    plain, html = [], []

    def walk(part):
        if part.get("filename"):
            return

        mime = part.get("mimeType", "").lower()
        data = (part.get("body") or {}).get("data")

        if data and mime == "text/plain":
            plain.append(_b64decode(data))
        elif data and mime == "text/html":
            html.append(_b64decode(data))

        for sub in part.get("parts") or []:
            walk(sub)

    walk(payload)

    text_body = "\n".join(plain)
    html_body = "\n".join(html)

    if text_body:
        body, ctype = text_body, "text"
    elif html_body:
        body, ctype = html_body, "html"
    else:
        body, ctype = "", "text"

    return {
        "id": msg.get("id", ""),
        "thread_id": msg.get("threadId", ""),
        "from": headers.get("from", ""),
        "subject": headers.get("subject", ""),
        "body": body,
        "content_type": ctype,

        # Preserve both MIME representations.
        "text_body": text_body,
        "html_body": html_body,

        # Reply and threading metadata.
        "reply_to": headers.get("reply-to", ""),
        "message_id": headers.get("message-id", ""),
        "in_reply_to": headers.get("in-reply-to", ""),
        "references": headers.get("references", ""),

        # Authentication evidence; not proof of content safety.
        "authentication_results": headers.get(
            "authentication-results", ""
        ),
        "received_spf": headers.get("received-spf", ""),
    }

def build_raw_mime(to, subject, body, in_reply_to=None, references=None):
    ZORA_SIGNATURE = """Best regards,
ZORA | Intelligent AI Assistant
Your AI-powered personal productivity companion

Smart assistance. Secure execution. Human-approved actions.
Powered by ZORA — Zero-Trust AI Workflows."""

ZORA_SIGNATURE = """Best regards,
ZORA | Intelligent AI Assistant
Your AI-powered personal productivity companion

Smart assistance. Secure execution. Human-approved actions.
Powered by ZORA — Zero-Trust AI Workflows."""

def add_zora_signature(body):
    body = str(body or "").strip()

    # Prevent duplicate ZORA signatures.
    if "ZORA | Intelligent AI Assistant" in body:
        return body

    # Remove unfinished signature placeholders.
    lines = [
        line for line in body.splitlines()
        if not (
            line.strip().startswith("[")
            and line.strip().endswith("]")
        )
    ]

    # Remove an existing generic sign-off.
    while lines and lines[-1].strip().lower() in {
        "best regards,", "best regards",
        "regards,", "regards",
        "sincerely,", "sincerely"
    }:
        lines.pop()

    body = "\n".join(lines).rstrip()

    return f"{body}\n\n{ZORA_SIGNATURE}" if body else ZORA_SIGNATURE


def build_raw_mime(to, subject, body, in_reply_to=None, references=None):
    """Build a Gmail-compatible RFC 822 message with optional reply headers."""
    for value in (to, subject, in_reply_to or "", references or ""):
        if "\n" in value or "\r" in value:
            raise ValueError("header values must be one line")

    m = EmailMessage()
    m["To"], m["Subject"] = to, subject

    if in_reply_to:
        m["In-Reply-To"] = in_reply_to
        reference_chain = (references or "").strip()
        if in_reply_to not in reference_chain.split():
            reference_chain = f"{reference_chain} {in_reply_to}".strip()
        m["References"] = reference_chain or in_reply_to
    elif references:
        m["References"] = references

    m.set_content(add_zora_signature(body))
    return base64.urlsafe_b64encode(m.as_bytes()).decode("ascii")


# ----- WhatsApp Provider (WAHA will be added here next) ---------------------

# ----- Level 7a: Real Gmail provider ----------------------------------------
class GmailMailbox:
    """Real Gmail API provider with persistent OAuth authentication."""

    SCOPES = [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/gmail.send",
    ]

    def __init__(self, client_secret_file="client_secret.json",
                 token_file="token.json", service=None):
        self.client_secret_file = client_secret_file
        self.token_file = token_file
        self.service = service

    def authenticate(self):
        from pathlib import Path
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        creds = None
        token_path = Path(self.token_file)

        if token_path.exists():
            try:
                creds = Credentials.from_authorized_user_file(
                    str(token_path), self.SCOPES
                )
            except (ValueError, OSError):
                creds = None

        if creds and not creds.has_scopes(self.SCOPES):
            creds = None

        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())

        if not creds or not creds.valid:
            flow = InstalledAppFlow.from_client_secrets_file(
                self.client_secret_file, self.SCOPES
            )
            creds = flow.run_local_server(
                port=0,
                access_type="offline",
                prompt="consent"
            )

        token_path.write_text(creds.to_json(), encoding="utf-8")

        self.service = build(
            "gmail", "v1", credentials=creds,
            cache_discovery=False
        )
        return self

    def _api(self):
        if self.service is None:
            self.authenticate()
        return self.service

    def list(self, query: str = ""):
        kwargs = {
            "userId": "me",
            "labelIds": ["INBOX"],
            "maxResults": 10,
        }
        if query:
            kwargs["q"] = query
        response = self._api().users().messages().list(**kwargs).execute()

        emails = []

        for item in response.get("messages", []):
            msg = self._api().users().messages().get(
                userId="me",
                id=item["id"],
                format="metadata",
                metadataHeaders=["From", "Subject"]
            ).execute()

            headers = {
                h["name"].lower(): h["value"]
                for h in msg.get("payload", {}).get("headers", [])
            }

            emails.append({
                "id": msg["id"],
                "from": headers.get("from", ""),
                "subject": headers.get("subject", "")
            })

        return emails

    def get(self, message_id):
        import os, base64, tempfile
        api = self._api()
        msg = api.users().messages().get(
            userId="me",
            id=message_id,
            format="full"
        ).execute()

        parsed = parse_gmail_message(msg)
        attachments = []

        def collect(part):
            fname = part.get("filename")
            body = part.get("body") or {}
            att_id = body.get("attachmentId")
            if fname and att_id:
                att_data = api.users().messages().attachments().get(
                    userId="me",
                    messageId=message_id,
                    id=att_id
                ).execute()
                raw = att_data.get("data", "")
                if raw:
                    save_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "docs")
                    os.makedirs(save_dir, exist_ok=True)
                    safe_name = os.path.basename(fname)
                    out_path = os.path.join(save_dir, safe_name)
                    with open(out_path, "wb") as f:
                        f.write(base64.urlsafe_b64decode(raw + "=="))
                    attachments.append({
                        "filename": safe_name,
                        "mimeType": part.get("mimeType", ""),
                        "path": f"docs/{safe_name}",
                    })
            for sub in part.get("parts") or []:
                collect(sub)

        payload = msg.get("payload") or {}
        collect(payload)
        if attachments:
            parsed["attachments"] = attachments
        return parsed

    def send(self, to, subject, body, thread_id=None, in_reply_to=None, references=None):
        raw = build_raw_mime(
            to, subject, body,
            in_reply_to=in_reply_to,
            references=references
        )

        message = {"raw": raw}
        if thread_id:
            message["threadId"] = thread_id

        response = self._api().users().messages().send(
            userId="me",
            body=message
        ).execute()

        return {
            "status": "sent",
            "id": response.get("id"),
            "thread_id": response.get("threadId"),
            "to": to
        }


class WAHAMessenger:
    """Self-hosted WAHA WhatsApp HTTP API sender."""

    def __init__(self, base_url="http://localhost:3000", session="default", api_key=""):
        self.base_url = base_url.rstrip("/")
        self.session = session
        self.api_key = api_key

    def send(self, to: str, text: str, attachment=None) -> dict:
        import os
        import re
        import requests

        digits = re.sub(r"\D", "", str(to or ""))
        if len(digits) == 10:
            digits = "91" + digits
        elif digits.startswith("9191") and len(digits) == 14:
            digits = digits[2:]

        if len(digits) < 10:
            return {"status": "error", "error": "invalid phone number"}
        if not isinstance(text, str) or not text.strip():
            return {"status": "error", "error": "empty_message"}

        body = text
        if attachment:
            body = f"{text}\n\n[Shared document: {os.path.basename(str(attachment))}]"

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-Api-Key"] = self.api_key

        payload = {
            "session": self.session,
            "chatId": f"{digits}@c.us",
            "text": body,
        }

        try:
            resp = requests.post(
                f"{self.base_url}/api/sendText",
                headers=headers,
                json=payload,
                timeout=15,
            )
            data = resp.json() if resp.content else {}
            if resp.status_code >= 400:
                return {
                    "status": "error",
                    "error": data.get("message", f"HTTP {resp.status_code}"),
                    "response": data,
                }
            msg_id = (
                data.get("id")
                or ((data.get("_data") or {}).get("id") or {}).get("_serialized")
                or "waha_sent"
            )
            return {
                "status": "accepted",
                "message_id": str(msg_id),
                "response": data,
            }
        except Exception as exc:
            return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}


_WAHA_CONTACTS_CACHE = {"ts": 0.0, "items": []}


def search_waha_contacts(query: str, base_url="http://localhost:3000", session="default", api_key="") -> list:
    """Query live WhatsApp contacts from WAHA with smart caching and saved-contact priority."""
    import os
    import re
    import time
    import requests

    q = (query or "").strip().lower()
    if not q:
        return []

    url = (os.environ.get("WAHA_URL") or base_url).rstrip("/")
    sess = os.environ.get("WAHA_SESSION") or session
    key = os.environ.get("WAHA_API_KEY") or api_key
    headers = {"X-Api-Key": key} if key else {}

    now = time.time()
    if not _WAHA_CONTACTS_CACHE["items"] or (now - _WAHA_CONTACTS_CACHE["ts"]) > 300:
        try:
            resp = requests.get(
                f"{url}/api/contacts/all",
                params={"session": sess},
                headers=headers,
                timeout=30,
            )
            if resp.status_code < 400 and resp.content:
                data = resp.json()
                if isinstance(data, list):
                    _WAHA_CONTACTS_CACHE["items"] = data
                    _WAHA_CONTACTS_CACHE["ts"] = now
        except Exception:
            pass

    seen_numbers = set()
    matches = []
    for c in _WAHA_CONTACTS_CACHE["items"]:
        if not isinstance(c, dict):
            continue
        raw_id = c.get("id")
        cid = raw_id.get("_serialized", "") if isinstance(raw_id, dict) else str(raw_id or "")
        if not cid.endswith("@c.us"):
            continue

        digits = re.sub(r"\D", "", cid.split("@")[0])
        if not digits or digits in seen_numbers:
            continue

        candidates = [
            str(c.get("name") or "").strip(),
            str(c.get("shortName") or "").strip(),
            str(c.get("pushname") or "").strip(),
            str(c.get("verifiedName") or "").strip(),
        ]
        display_name = next((n for n in candidates if n and not n.startswith("+")), "")
        if not display_name:
            continue

        haystack = " ".join(candidates).lower()
        if q in haystack or all(part in haystack for part in q.split()):
            seen_numbers.add(digits)
            matches.append({
                "name": display_name,
                "whatsapp": digits,
                "is_saved": bool(c.get("isMyContact")),
                "source": "waha_live",
            })

    # Rank saved phonebook contacts (isMyContact=True) and exact prefix matches first
    matches.sort(key=lambda m: (not m["is_saved"], not m["name"].lower().startswith(q), len(m["name"])))
    return matches[:10]

