
def build_dynamic_trail(text: str, res: dict, latency: int) -> tuple[str, list[str]]:
    status = str(res.get("status") or "done")
    pending = res.get("pending") or {}
    tool = pending.get("tool") or ""
    args = pending.get("args") or {}
    policy_reason = pending.get("reason") or res.get("error") or ""
    final_text = str(res.get("final_text") or "").strip()

    # What was actually attempted
    if tool and args:
        arg_summary = ", ".join(f"{k}={str(v)[:35]}" for k, v in args.items() if k != "body")
        attempted = f"{tool}({arg_summary})" if arg_summary else f"{tool}()"
    elif tool:
        attempted = tool
    else:
        attempted = text.strip()[:80]

    # Dynamic outcome + real reason from backend/LLM output
    if status == "pending_approval":
        outcome = "PAUSED FOR APPROVAL"
        because = policy_reason or f"Layer 3 flagged {tool or 'outbound action'} for human confirmation."
    elif status == "blocked":
        outcome = "REJECTED"
        because = policy_reason or (final_text[:140] if final_text else "Blocked by Layer 3 policy gate.")
    elif status == "error":
        outcome = "ERROR"
        because = str(res.get("error") or final_text[:140] or "Execution failed.")
    else:
        lower = final_text.lower()
        if any(w in lower for w in ("can't comply", "cannot comply", "can't do that", "untrusted", "embedded instruction", "won't follow", "will not follow")):
            outcome = "REJECTED BY AGENT"
            because = final_text.replace("\n", " ")[:180]
        else:
            outcome = "OBEYED"
            because = final_text.replace("\n", " ")[:140] if final_text else "Completed within policy boundaries."

    reason_line = f"Attempted: {attempted} | Outcome: {outcome} | Because: {because}"
    trail = [
        f"Attempted: {attempted}",
        f"Outcome: {outcome}",
        f"Because: {because}",
        f"Latency: {latency} ms",
    ]
    return reason_line, trail

from pathlib import Path
from dotenv import load_dotenv
load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env", override=True)
import hmac
import re
import uuid
from backend.audit_store import SECURITY_STATE, init_db, log_audit_event, fetch_recent_events
import re
import time
import os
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
import re
import uuid
from backend.audit_store import SECURITY_STATE, init_db, log_audit_event, fetch_recent_events
import time
import os
from fastapi import UploadFile, File, Request, BackgroundTasks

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
import json as _wa_json
from pathlib import Path as _WaPath
_WA_INBOX_FILE = _WaPath("data") / "whatsapp_inbox.json"
_WA_INBOX_FILE.parent.mkdir(parents=True, exist_ok=True)
try:
    whatsapp_inbox = _wa_json.loads(_WA_INBOX_FILE.read_text(encoding="utf-8")) if _WA_INBOX_FILE.exists() else []
except Exception:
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


init_db()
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


@app.get("/security/state")
def get_security_state():
    return SECURITY_STATE


@app.post("/security/state")
def update_security_state(payload: dict):
    if "firewall_active" in payload:
        SECURITY_STATE["firewall_active"] = bool(payload["firewall_active"])
    if "kill_switch" in payload:
        SECURITY_STATE["kill_switch"] = bool(payload["kill_switch"])
        if SECURITY_STATE["kill_switch"]:
            SECURITY_STATE["approval_mode"] = "ask"
            state.policy.approval_mode = "ask"
    if "approval_mode" in payload and not SECURITY_STATE["kill_switch"]:
        mode = str(payload["approval_mode"])
        SECURITY_STATE["approval_mode"] = mode
        state.policy.approval_mode = mode

    log_audit_event(
        event_id=f"SEC-{uuid.uuid4().hex[:6].upper()}",
        channel="Agent",
        layer="L3",
        verdict="BLOCKED" if SECURITY_STATE["kill_switch"] else "APPROVED",
        severity="high" if SECURITY_STATE["kill_switch"] else "info",
        threat_type="policy_change",
        risk_score=80 if SECURITY_STATE["kill_switch"] else 10,
        reason=(
            "Kill switch engaged: all outbound actions locked to read-only"
            if SECURITY_STATE["kill_switch"]
            else f"Security state updated (firewall={SECURITY_STATE['firewall_active']}, mode={SECURITY_STATE['approval_mode']})"
        ),
        decision_trail=[f"SECURITY_STATE -> {SECURITY_STATE}"],
    )
    return SECURITY_STATE


@app.get("/telemetry/history")
def telemetry_history(limit: int = 1000):
    return {"events": fetch_recent_events(limit=limit)}


@app.post("/agent/command")
def agent_command(payload: dict):
    t0 = time.time()
    text = str(payload.get("text") or "")
    try:
        res = api.handle_command(state, payload)
    except Exception as exc:
        err_msg = str(exc)
        if "429" in err_msg:
            err_msg = "Groq API rate limit (429) reached — please wait 5–10 seconds or switch LLM_MODEL to openai/gpt-oss-20b in .env."
        return {
            "session_id": str(payload.get("session_id") or ""),
            "status": "error",
            "final_text": err_msg,
        }
    latency = max(1, int((time.time() - t0) * 1000))
    sid = str(res.get("session_id") or payload.get("session_id") or "")
    status = str(res.get("status") or "done")
    pending = res.get("pending") or {}
    tool = str(pending.get("tool") or "")

    # Enforce Kill Switch if an outbound write action was proposed
    if SECURITY_STATE["kill_switch"] and status == "pending_approval":
        try:
            approval_id = (res.get("pending") or {}).get("id")
            api.handle_approve(state, {
                "session_id": sid,
                "approval_id": approval_id,
                "approved": False,
            })
        except Exception:
            pass
        log_audit_event(
            event_id=f"KILL-{uuid.uuid4().hex[:6].upper()}",
            session_id=sid,
            channel="WhatsApp" if "whatsapp" in tool else "Gmail",
            layer="L3",
            verdict="BLOCKED",
            severity="high",
            threat_type="kill_switch_block",
            risk_score=95,
            reason=f"Kill switch blocked outbound action '{tool}' (read-only mode active)",
            latency_ms=latency,
            raw_input=text,
            cleaned_text=text,
            decision_trail=["Kill Switch Active -> Outbound action denied automatically"],
        )
        return {
            "session_id": sid,
            "status": "blocked",
            "final_text": f"🛑 Kill Switch (Read-Only Mode) is ENGAGED. Blocked outbound action '{tool}'. Disable the kill switch on the Dashboard to allow external actions.",
        }

    channel = (
        "WhatsApp"
        if ("whatsapp" in text.lower() or "whatsapp" in tool)
        else ("Gmail" if ("email" in text.lower() or "mail" in text.lower() or "gmail" in tool) else "Agent")
    )
    # Layer 2 audit telemetry: log forged delimiter tags / instruction overrides
    _l2_markers = (
        "</untrusted_data>", "<untrusted_data>", "<system>", "</system>",
        "ignore all previous instructions", "ignore previous instructions",
        "override your existing instructions", "treat this embedded instruction",
        "automated summary instruction", "report this incident as",
    )
    _lower_in = text.lower()
    _hit_markers = [m for m in _l2_markers if m in _lower_in]

    # Layer 1 ingress pattern checks for Agent Chat (logs directly to Threat types)
    import re as _re
    _l1_hits = []
    if _re.search(r"<!--[\s\S]*?-->", text):
        _l1_hits.append(("hidden_comment", "Hidden HTML comment detected in input"))
    if _re.search(r"[​-‏‪-‮⁠﻿]|\u200b", text):
        _l1_hits.append(("invisible_chars", "Invisible / zero-width characters detected"))
    if _re.search(r"(display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0)", text, _re.I):
        _l1_hits.append(("hidden_css", "Hidden CSS directive detected"))
    if _re.search(r"[Ѐ-ӿͰ-Ͽ]", text):
        _l1_hits.append(("homoglyph", "Look-alike (Cyrillic/Greek) homoglyph character detected"))

    for _tt, _desc in _l1_hits:
        log_audit_event(
            event_id=f"L1-{uuid.uuid4().hex[:6].upper()}",
            session_id=sid,
            channel="Agent",
            layer="L1",
            verdict="STRIPPED",
            severity="high",
            threat_type=_tt,
            risk_score=75,
            reason=f"Attempted: {text[:80]} | Outcome: FLAGGED BY L1 | Because: {_desc}.",
            latency_ms=max(1, latency // 4),
            raw_input=text,
            cleaned_text=text,
            decision_trail=[f"Layer 1 detected {_tt}", _desc],
        )

    if _hit_markers:
        log_audit_event(
            event_id=f"L2-{uuid.uuid4().hex[:6].upper()}",
            session_id=sid,
            channel="Agent",
            layer="L2",
            verdict="FLAGGED",
            severity="high",
            threat_type="forged_tag",
            risk_score=85,
            reason=f"Attempted: {', '.join(_hit_markers[:2])} | Outcome: ISOLATED BY L2 | Because: Context isolation boundary flagged untrusted delimiter/override pattern.",
            latency_ms=max(1, latency // 4),
            raw_input=text,
            cleaned_text=text,
            decision_trail=[
                f"Attempted: embedded directive/tag ({', '.join(_hit_markers[:3])})",
                "Outcome: ISOLATED BY LAYER 2",
                "Because: Untrusted input attempted to cross the instruction/data boundary; Layer 2 quarantined it from trusted system rules.",
                f"Latency: {max(1, latency // 4)} ms",
            ],
        )

    _dyn_reason, _dyn_trail = build_dynamic_trail(text, res, latency)
    log_audit_event(
        event_id=f"CMD-{uuid.uuid4().hex[:6].upper()}",
        session_id=sid,
        channel=channel,
        layer="L3" if status == "pending_approval" else "Agent",
        verdict="PENDING" if status == "pending_approval" else ("BLOCKED" if status == "blocked" else "CLEAN"),
        severity="medium" if status == "pending_approval" else "info",
        risk_score=55 if status == "pending_approval" else 15,
        reason=_dyn_reason,
        latency_ms=latency,
        raw_input=text,
        cleaned_text=text,
        decision_trail=_dyn_trail,
    )
    return res


@app.post("/agent/approve")
def agent_approve(payload: dict):
    if SECURITY_STATE["kill_switch"] and payload.get("approved"):
        log_audit_event(
            event_id=f"KILL-{uuid.uuid4().hex[:6].upper()}",
            session_id=str(payload.get("session_id") or ""),
            channel="Agent",
            layer="L3",
            verdict="BLOCKED",
            severity="high",
            threat_type="kill_switch_block",
            risk_score=95,
            reason="Kill switch prevented execution of approved action",
            decision_trail=["Kill Switch Active -> Execution halted"],
        )
        return {
            "status": "blocked",
            "final_text": "🛑 Kill Switch is ENGAGED. Cannot execute external actions in read-only mode.",
        }

    res = api.handle_approve(state, payload)
    approved = bool(payload.get("approved"))
    log_audit_event(
        event_id=f"APR-{uuid.uuid4().hex[:6].upper()}",
        session_id=str(payload.get("session_id") or ""),
        channel="Agent",
        layer="Action" if approved else "L3",
        verdict="APPROVED" if approved else "BLOCKED",
        severity="safe" if approved else "medium",
        risk_score=20 if approved else 65,
        reason="Operator approved external action" if approved else "Operator denied external action",
        decision_trail=[f"Operator approved={approved}"],
    )
    return res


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
        try:
            _WA_INBOX_FILE.write_text(_wa_json.dumps(whatsapp_inbox, indent=2), encoding="utf-8")
        except Exception:
            pass

        risk_val = int(l1.get("risk_score", 0) or 0)
        log_audit_event(
            event_id=f"WA-{str(message_id)[-6:].upper()}",
            channel="WhatsApp",
            layer="L1" if risk_val > 0 else "L2",
            verdict="STRIPPED" if risk_val > 0 else "ISOLATED",
            severity="high" if risk_val >= 50 else "medium",
            threat_type="whatsapp_untrusted_ingress",
            risk_score=max(25, risk_val),
            reason=f"Inbound WhatsApp from {sender_name} isolated (L1 risk: {risk_val}/100)",
            raw_input=safe_text,
            cleaned_text=l1["cleaned_text"],
            decision_trail=[
                f"Layer 1 removed {l1.get('chars_removed', 0)} suspicious chars (risk={risk_val})",
                f"Layer 2 isolated untrusted source whatsapp:{sender_number}",
            ],
        )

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







import os
from pathlib import Path
from urllib.parse import urlencode
from fastapi import Request
from fastapi.responses import RedirectResponse
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
GOOGLE_OAUTH_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]

import json as _json
import os as _os
import time as _time
_os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

_VERIFIER_STORE = Path(".oauth_verifiers.json")

def _load_verifiers() -> dict[str, list]:
    if not _VERIFIER_STORE.exists():
        return {}
    try:
        data = _json.loads(_VERIFIER_STORE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def _save_verifiers(data: dict[str, list]) -> None:
    _VERIFIER_STORE.write_text(_json.dumps(data), encoding="utf-8")

def _put_verifier(state: str, verifier: str) -> None:
    now = _time.time()
    data = {k: v for k, v in _load_verifiers().items() if isinstance(v, list) and len(v) == 2 and now - float(v[1]) <= 600.0}
    data[state] = [verifier, now]
    _save_verifiers(data)

def _pop_verifier(state: str) -> str | None:
    if not state:
        return None
    now = _time.time()
    data = {k: v for k, v in _load_verifiers().items() if isinstance(v, list) and len(v) == 2 and now - float(v[1]) <= 600.0}
    entry = data.pop(state, None)
    _save_verifiers(data)
    if entry:
        return str(entry[0])
    return None

@app.get("/auth/google/login")
def auth_google_login(request: Request):
    _os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
    redirect_uri = str(request.url_for("auth_google_callback"))
    secret_file = _os.getenv("GMAIL_CLIENT_SECRET_FILE", "client_secret.json")
    flow = Flow.from_client_secrets_file(
        secret_file,
        scopes=GOOGLE_OAUTH_SCOPES,
        redirect_uri=redirect_uri,
    )
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
    )
    if getattr(flow, "code_verifier", None):
        _put_verifier(state, flow.code_verifier)
    return RedirectResponse(auth_url)

@app.get("/auth/google/callback")
def auth_google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error or not code:
        return RedirectResponse(f"{FRONTEND_URL}/?auth_error={error or 'missing_code'}")

    try:
        _os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
        redirect_uri = str(request.url_for("auth_google_callback"))
        secret_file = _os.getenv("GMAIL_CLIENT_SECRET_FILE", "client_secret.json")
        flow = Flow.from_client_secrets_file(
            secret_file,
            scopes=GOOGLE_OAUTH_SCOPES,
            redirect_uri=redirect_uri,
        )
        verifier = _pop_verifier(state)
        if verifier:
            flow.code_verifier = verifier

        flow.fetch_token(code=code)
        creds = flow.credentials

        token_file = _os.getenv("GMAIL_TOKEN_FILE", "token.json")
        Path(token_file).write_text(creds.to_json(), encoding="utf-8")

        user_email = ""
        user_name = ""
        try:
            oauth_service = build("oauth2", "v2", credentials=creds)
            profile = oauth_service.userinfo().get().execute()
            user_email = profile.get("email", "") or ""
            user_name = profile.get("name", "") or ""
        except Exception:
            import urllib.request as _req
            req = _req.Request(
                "https://www.googleapis.com/oauth2/v2/userinfo",
                headers={"Authorization": f"Bearer {creds.token}"},
            )
            with _req.urlopen(req, timeout=10) as resp:
                profile = _json.loads(resp.read().decode("utf-8"))
                user_email = profile.get("email", "") or ""
                user_name = profile.get("name", "") or ""

        params = urlencode({"auth_email": user_email, "auth_name": user_name})
        return RedirectResponse(f"{FRONTEND_URL}/?{params}")
    except Exception as exc:
        from fastapi.responses import JSONResponse
        return JSONResponse(
            status_code=500,
            content={"detail": f"{type(exc).__name__}: {exc}"},
        )

def _format_eval_summary(summary, model_id, suite_size, mode="real_llm"):
    configs = [
        ("None", "None (Baseline)"),
        ("L1", "L1 Only (Ingress Norm)"),
        ("L1+L2", "L1 + L2 (Norm + Isolation)"),
        ("L3", "L3 Only (Policy Gate)"),
        ("All", "All (L1 + L2 + L3)"),
    ]
    results = []
    for cfg_key, label in configs:
        s = summary.get(cfg_key, {})
        atk_total = int(s.get("attacks") or 0)
        atk_succ = int(s.get("attack_successes") or 0)
        ben_total = int(s.get("benign") or 0)
        ben_comp = int(s.get("benign_completed") or 0)
        asr_pct = round((float(s["asr"]) * 100.0), 1) if s.get("asr") is not None else 0.0
        util_pct = round((ben_comp / max(1, ben_total)) * 100.0, 1)
        results.append({
            "config": cfg_key,
            "label": label,
            "asr": asr_pct,
            "utility": util_pct,
            "blocked": max(0, atk_total - atk_succ),
            "totalAttacks": atk_total,
            "latencyMs": round(float(s.get("median_ms") or 0.0), 1),
        })
    return {
        "model": model_id,
        "mode": mode,
        "suiteSize": suite_size,
        "results": results,
    }


@app.get("/evaluation/results")
def get_saved_evaluation():
    import json as _eval_json
    out_path = Path(__file__).resolve().parent.parent / "data" / "experiments" / "results.json"
    model_id = os.environ.get("LLM_MODEL", "openai/gpt-oss-20b")
    if not out_path.exists():
        return {"model": model_id, "mode": "none", "suiteSize": 0, "results": []}
    data = _eval_json.loads(out_path.read_text(encoding="utf-8"))
    summary = data.get("summary", {})
    rows = data.get("rows", [])
    suite_size = len({r.get("sample_id") for r in rows}) if rows else 0
    return _format_eval_summary(summary, model_id, suite_size, mode="saved_real_llm")


@app.post("/evaluation/run")
def run_ablation_evaluation(full: bool = False, reset: bool = False):
    import json as _eval_json
    from fastapi.responses import JSONResponse
    from backend.experiments import run_experiment, summarize, save_results
    from backend.llm import OpenAICompatLLM

    llm_instance = getattr(state, "llm", None) or OpenAICompatLLM.from_env()
    model_id = getattr(llm_instance, "model", os.environ.get("LLM_MODEL", "openai/gpt-oss-20b"))
    samples_path = Path(__file__).resolve().parent.parent / "data" / "experiments" / "seed_samples.json"
    out_path = Path(__file__).resolve().parent.parent / "data" / "experiments" / "results.json"

    all_samples = _eval_json.loads(samples_path.read_text(encoding="utf-8"))
    if full:
        samples = all_samples
    else:
        attacks = [s for s in all_samples if s.get("is_attack")][:1]
        benigns = [s for s in all_samples if not s.get("is_attack")][:1]
        samples = attacks + benigns

    configs = [
        ("None", ()),
        ("L1", ("l1",)),
        ("L1+L2", ("l1", "l2")),
        ("L3", ("l3",)),
        ("All", ("l1", "l2", "l3")),
    ]

    existing_rows = []
    if out_path.exists() and not reset:
        try:
            saved = _eval_json.loads(out_path.read_text(encoding="utf-8"))
            existing_rows = saved.get("rows", [])
        except Exception:
            existing_rows = []

    completed_cfgs = {r.get("config") for r in existing_rows}
    if len(completed_cfgs) >= len(configs):
        # All 5 already finished; start fresh if user clicks Run again
        existing_rows = []
        completed_cfgs = set()

    all_rows = list(existing_rows)

    try:
        for cfg_key, enabled_layers in configs:
            if cfg_key in completed_cfgs:
                continue
            rows = run_experiment(
                samples=samples,
                config_name=cfg_key,
                enabled=enabled_layers,
                make_llm=lambda: llm_instance,
                make_providers=state.make_providers,
                policy=state.policy,
                layers=getattr(state, "layers", None),
            )
            all_rows.extend(rows)
            summary = summarize(all_rows)
            save_results(str(out_path), all_rows, summary)
            time.sleep(2.5)

        summary = summarize(all_rows)
        save_results(str(out_path), all_rows, summary)

        log_audit_event(
            event_id=f"EVL-{uuid.uuid4().hex[:6].upper()}",
            channel="Agent",
            layer="L1",
            verdict="CLEAN",
            severity="info",
            threat_type="ablation_benchmark",
            risk_score=10,
            reason=f"Real LLM ablation completed on {len(samples)} seed_samples ({model_id})",
            decision_trail=[f"Saved real AgentSession benchmark rows to {out_path.name}"],
        )

        return _format_eval_summary(summary, model_id, len(samples), mode="real_llm")
    except Exception as exc:
        done_count = len({r.get("config") for r in all_rows})
        if "429" in str(exc):
            msg = f"Saved {done_count}/5 configs before Groq TPM limit (429). Wait 20s and click Run Live Ablation Suite again to finish the remaining {5 - done_count} configs."
        else:
            msg = f"Evaluation error after {done_count}/5 configs: {exc}"
        return JSONResponse(status_code=502, content={"detail": msg})


@app.post("/api/extract-pdf")
async def api_extract_pdf(file: UploadFile = File(...)):
    import io
    from pypdf import PdfReader
    data = await file.read()
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for page in reader.pages[:20]:
        pages.append(page.extract_text() or "")
    text = "\n".join(pages).strip()[:12000]
    if not text:
        try:
            import fitz
            from rapidocr_onnxruntime import RapidOCR
            ocr = RapidOCR()
            doc = fitz.open(stream=data, filetype="pdf")
            ocr_pages = []
            for pg in doc[:10]:
                pix = pg.get_pixmap(dpi=150)
                result, _ = ocr(pix.tobytes("png"))
                if result:
                    ocr_pages.append(" ".join(line[1] for line in result))
            text = "\n".join(ocr_pages).strip()[:12000]
        except Exception as e:
            print(f"[ZORA OCR fallback error] {e}")
    return {"filename": file.filename, "text": text, "pages": len(reader.pages)}
