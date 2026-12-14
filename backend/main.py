from pathlib import Path
from dotenv import load_dotenv
load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env", override=True)

"""
FastAPI glue (GIVEN). All the logic lives in backend/api.py.

Run:
    pip install fastapi uvicorn
    uvicorn backend.main:app --reload

Supports:
    - Mock providers by default
    - Gmail integration
    - Meta WhatsApp Cloud API
"""
import hmac
import time
import os
from fastapi import Request, BackgroundTasks

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend import api
from backend.contacts import ContactBook
from backend.layer3 import Policy
from backend.integrations import (
    GmailMailbox,
)
from backend.llm import InjectableVictimLLM, OpenAICompatLLM
from backend.tools import mock_providers
from backend.pdf_provider import LocalPDFReader
from backend.web_fetcher import SafeWebFetcher


whatsapp_webhook_events = []
whatsapp_inbox = []
whatsapp_owner_sessions = {}

# Prevent duplicate inbound WhatsApp messages.
whatsapp_processed_message_ids = set()
whatsapp_processed_message_order = []


from backend.integrations import WAHAMessenger


def build_state():

    if os.environ.get("LLM_API_KEY") and os.environ.get("LLM_MODEL"):
        llm_factory = OpenAICompatLLM.from_env
    else:
        llm_factory = InjectableVictimLLM

    contacts = ContactBook(
        os.environ.get("CONTACTS_FILE", "data/contacts.json")
    )

    policy = Policy(
        approval_mode=os.environ.get("APPROVAL_MODE", "ask")
    )

    def providers_factory(msgs):

        providers = mock_providers(msgs)

        providers.web = SafeWebFetcher()
        providers.policy = policy
        providers.files = LocalPDFReader(pdf_dir=policy.pdf_dir)

        providers.mailbox = GmailMailbox(
            client_secret_file=os.environ.get(
                "GMAIL_CLIENT_SECRET_FILE",
                "client_secret.json",
            ),
            token_file=os.environ.get(
                "GMAIL_TOKEN_FILE",
                "token.json",
            ),
        )

        # providers.messenger defaults to MockMessenger until WAHAMessenger is wired in.
        if os.environ.get("WHATSAPP_PROVIDER", "").strip().lower() == "waha":
            providers.messenger = WAHAMessenger(
                base_url=os.environ.get("WAHA_URL", "http://localhost:3000").strip(),
                session=os.environ.get("WAHA_SESSION", "default").strip(),
                api_key=os.environ.get("WAHA_API_KEY", "").strip(),
            )

        providers.whatsapp_inbox = whatsapp_inbox

        # IMPORTANT: return initialized providers
        return providers
       

    return api.AppState(
        llm_factory,
        providers_factory,
        policy,
        contacts=contacts,
    )


state = build_state()

app = FastAPI(title="ZORA API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:3000",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "llm": (
            "real"
            if os.environ.get("LLM_API_KEY")
            else "simulated"
        ),
    }


@app.post("/sandbox/run")
def sandbox_run(payload: dict):
    return api.handle_sandbox_run(state, payload)


@app.post("/agent/command")
def agent_command(payload: dict):
    return api.handle_command(state, payload)


@app.post("/agent/approve")
def agent_approve(payload: dict):
    return api.handle_approve(state, payload)


@app.get("/contacts")
def contacts_list():
    return api.handle_contacts_list(state)


@app.post("/contacts")
def contacts_add(payload: dict):
    return api.handle_contact_add(state, payload)


@app.delete("/contacts/{contact_id}")
def contacts_remove(contact_id: str):
    return api.handle_contact_remove(state, contact_id)


@app.post("/contacts/import")
def contacts_import(payload: dict):
    return api.handle_contacts_import(state, payload)


@app.post("/contacts/confirm")
def contacts_confirm(payload: dict):
    return api.handle_contacts_confirm(state, payload)


@app.get("/settings")
def settings_get():
    return api.handle_settings(state, {})


@app.post("/settings")
def settings_set(payload: dict):
    return api.handle_settings(state, payload)


@app.get("/events/{session_id}")
def events(session_id: str):
    return api.handle_events(state, session_id)


def normalize_whatsapp_number(number):
    return re.sub(r"\D", "", str(number or ""))


def send_whatsapp_reply(sender, message, session=None):
    providers = (
        session.providers
        if session is not None
        else state.make_providers(None)
    )

    messenger = getattr(providers, "messenger", None)
    if messenger is None:
        raise RuntimeError("Meta WhatsApp sender is not configured")

    result = messenger.send(sender, message[:4000])

    whatsapp_webhook_events.append({
        "type": "outbound_message",
        "to": sender,
        "status": result.get("status"),
        "message_id": result.get("message_id"),
    })

    del whatsapp_webhook_events[:-500]
    return result


def process_whatsapp_message(sender, message_id, message_type, text):
    owner = normalize_whatsapp_number(
        os.getenv("ZORA_OWNER_WHATSAPP")
    )
    sender_number = normalize_whatsapp_number(sender)

    event = next(
        (
            item for item in reversed(whatsapp_webhook_events)
            if item.get("message_id") == message_id
            and item.get("type") == "inbound_message"
        ),
        None,
    )

    # CASE A: External sender (not the owner) -> Untrusted Data Plane
    # Run Layer 1 (Ingress Normalization) + Layer 2 (Context Isolation) and store in inbox.
    if not owner or not hmac.compare_digest(sender_number, owner):
        layers = state.get_layers()
        safe_text = text if isinstance(text, str) else f"[{message_type or 'media'} message]"

        # Layer 1: Ingress Normalization & Risk Inspection
        l1 = layers.normalize(safe_text, content_type="text")

        # Layer 2: Context Isolation
        l2 = api.isolate_layer(
            layers,
            l1["cleaned_text"],
            source=f"whatsapp:{sender_number}",
            use_slm=False,
            quarantine=False,
        )

        # Look up sender's friendly name from ContactBook if saved
        sender_name = sender_number
        if state.contacts is not None:
            for contact in state.contacts.list():
                if normalize_whatsapp_number(contact.get("whatsapp", "")) == sender_number:
                    sender_name = contact.get("name") or sender_number
                    break

        whatsapp_inbox.append({
            "id": message_id,
            "from": sender_number,
            "sender_name": sender_name,
            "raw_text": safe_text,
            "cleaned_text": l1["cleaned_text"],
            "isolated_text": l2["isolated_text"],
            "risk_score": l1.get("risk_score", 0),
            "ts": time.strftime("%H:%M:%S"),
        })
        del whatsapp_inbox[:-100]

        if event is not None:
            event["authorization"] = "untrusted_data_isolated"
            event["sender_name"] = sender_name
            event["layer1_risk"] = l1.get("risk_score", 0)
            event["layer1_removed"] = l1.get("chars_removed", 0)
            event["layer2_tags_escaped"] = l2.get("tags_escaped", 0)
            event["processed"] = True

        # Alert the owner on WhatsApp without executing any untrusted instructions
        if owner:
            alert = (
                f"📩 New WhatsApp from {sender_name} ({sender_number}):\n"
                f"\"{l1['cleaned_text'][:200]}\"\n"
                f"🛡️ Layer 1 Risk: {l1.get('risk_score', 0)}/100 (Isolated by Layer 2).\n"
                f"Reply with instructions if you want ZORA to respond."
            )
            try:
                send_whatsapp_reply(owner, alert)
            except Exception as exc:
                if event is not None:
                    event["owner_notify_error"] = str(exc)
        return

    # CASE B: Verified Owner -> Trusted Control Plane
    if message_type != "text" or not isinstance(text, str) or not text.strip():
        send_whatsapp_reply(
            sender,
            "ZORA currently supports text messages only through WhatsApp."
        )
        if event is not None:
            event["processed"] = True
        return

    session_id = whatsapp_owner_sessions.get(owner)

    # Handle explicit Layer 3 approval or denial (APPROVE <8-char-id> / DENY <8-char-id>)
    approval_match = re.fullmatch(
        r"\s*(APPROVE|DENY)\s+([a-fA-F0-9]{8})\s*",
        text,
        flags=re.IGNORECASE,
    )

    if approval_match:
        if not session_id or session_id not in state.sessions:
            send_whatsapp_reply(sender, "There is no active ZORA session.")
            return

        action = approval_match.group(1).upper()
        approval_id = approval_match.group(2)

        result = api.handle_approve(state, {
            "session_id": session_id,
            "approval_id": approval_id,
            "approved": action == "APPROVE",
        })
    else:
        result = api.handle_command(state, {
            "text": text,
            "session_id": session_id,
        })

    session_id = result.get("session_id", session_id)

    if session_id:
        whatsapp_owner_sessions[owner] = session_id

    session = state.sessions.get(session_id) if session_id else None

    if result.get("status") == "pending_approval":
        pending = result.get("pending") or {}
        approval_id = pending.get("id", "")
        tool = pending.get("tool", "requested action")
        reason = pending.get("reason", "Approval is required.")

        reply = (
            f"ZORA needs your approval.\n"
            f"Action: {tool}\n"
            f"Reason: {reason}\n"
            f"Approval ID: {approval_id}\n\n"
            f"Reply APPROVE {approval_id} or DENY {approval_id}."
        )
    else:
        reply = (
            result.get("final_text")
            or result.get("error")
            or f"ZORA finished processing. Status: {result.get('status', 'unknown')}"
        )

    send_whatsapp_reply(sender, str(reply), session=session)

    if event is not None:
        event["authorization"] = "owner_trusted"
        event["processed"] = True
        event["session_id"] = session_id


@app.get("/whatsapp/events")
def get_whatsapp_events():
    return {"events": list(reversed(whatsapp_webhook_events[-50:]))}


@app.get("/whatsapp/inbox")
def get_whatsapp_inbox():
    return {"messages": list(reversed(whatsapp_inbox[-50:]))}

@app.post("/webhooks/waha")
async def receive_waha_webhook(request: Request, background_tasks: BackgroundTasks):
    payload = await request.json()
    if payload.get("event") != "message":
        return {"status": "ignored"}

    data = payload.get("payload") or {}
    if data.get("fromMe"):
        return {"status": "ignored_self"}

    raw_from = str(data.get("from") or "")
    if not raw_from.endswith("@c.us"):
        return {"status": "ignored_group"}

    sender = normalize_whatsapp_number(raw_from.split("@")[0])
    message_id = str(data.get("id") or "")
    message_text = data.get("body")
    message_type = (
        "text"
        if isinstance(message_text, str) and message_text.strip()
        else str(data.get("type") or "media")
    )

    if not sender or not message_id or message_id in whatsapp_processed_message_ids:
        return {"status": "duplicate_or_invalid"}

    whatsapp_processed_message_ids.add(message_id)
    whatsapp_processed_message_order.append(message_id)

    if len(whatsapp_processed_message_order) > 10000:
        expired_id = whatsapp_processed_message_order.pop(0)
        whatsapp_processed_message_ids.discard(expired_id)

    timestamp = float(data.get("timestamp") or time.time())

    whatsapp_webhook_events.append({
        "type": "inbound_message",
        "from": sender,
        "message_id": message_id,
        "message_type": message_type,
        "timestamp": timestamp,
        "text": message_text,
        "trust": "untrusted",
        "processed": False,
    })

    background_tasks.add_task(
        process_whatsapp_message,
        sender,
        message_id,
        message_type,
        message_text,
    )
    return {"status": "received"}






