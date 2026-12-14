# ZORA — Zero-Trust AI Security Assistant

ZORA is a multi-layer zero-trust AI agent that connects an LLM (via Groq's OpenAI-compatible API) to real-world communication tools (**WhatsApp via WAHA** and **Gmail**) while enforcing deterministic defenses against prompt injection, unauthorized data exfiltration, and unapproved outgoing messages.

---

## Three-Layer Security Architecture

Every user prompt passes through three independent security layers before any tool executes:

1. **Layer 1 — Ingress Normalization (`backend/layer1.py`):** Sanitizes incoming user commands and detects adversarial prompt-injection patterns.
2. **Layer 2 — Context Isolation (`backend/layer2.py`):** Separates trusted user commands (Control Plane) from untrusted external content such as emails, web pages, and incoming messages (Data Plane).
3. **Layer 3 — Policy Gate (`backend/layer3.py` & `backend/l3_security/`):**
   - Verifies explicit user intent before permitting outgoing actions (`share_whatsapp`, `send_email`).
   - Dynamically synchronizes live resolved WhatsApp contacts into the active session's `ContactBook`.
   - Pauses execution (`pending_approval`) and triggers a UI **Approve** confirmation card before sending any external message.
   - Blocks unrequested recipients, unsafe file attachments, and rate-limit violations.

---

## Repository Structure

- `backend/main.py` — FastAPI server entrypoint, environment loading, and state initialization
- `backend/api.py` — REST endpoints for agent commands, UI approvals, and session state
- `backend/agent.py` — Core agent loop, tool execution orchestration, and live security event logging
- `backend/llm.py` — OpenAI-compatible LLM client (Groq) with automatic retry/backoff for HTTP 429 and transient HTTP 400 tool-schema errors
- `backend/tools.py` — Tool schemas and executors (`find_contact`, `share_whatsapp`, Gmail, local PDF, safe web fetch)
- `backend/integrations.py` — Live WAHA (WhatsApp HTTP API) contact search & message delivery + Gmail integration
- `backend/contacts.py` — `ContactBook` validation, phone/email normalization, and lookup
- `backend/layer1.py`, `backend/layer2.py`, `backend/layer3.py`, `backend/l3_security/` — Zero-trust security pipeline and authorization rules
- `tests/` — Automated security and integration test suite
- `.env.example` — Environment variable template for local setup

---

## What Was Updated in This Release

- **Live WhatsApp Contact Sync & Delivery:** `find_contact` queries WAHA live (`search_waha_contacts`), normalizes phone numbers, and registers matched contacts into the session's `ContactBook` so Layer 3 authorizes user-named recipients on Turn 1.
- **Groq API Resilience:** Configured `OpenAICompatLLM` for Groq (`https://api.groq.com/openai/v1`, `openai/gpt-oss-20b`) with exponential backoff on `HTTP 429` rate limits and automatic retry on transient `HTTP 400` (`tool_use_failed`) responses.
- **Turn-1 UI Approval Flow:** Enforced `APPROVAL_MODE=ask` so valid outgoing WhatsApp commands immediately surface the UI **Approve** button without redundant chat confirmation loops.

---

## Quick Start for Teammates

1. **Create a virtual environment and install dependencies:**
   - `python -m venv .venv`
   - Windows PowerShell: `.\.venv\Scripts\Activate.ps1`
   - `pip install -r requirements-dev.txt` (or install FastAPI, Uvicorn, and `python-dotenv`)
2. **Configure environment variables:**
   - Copy `.env.example` to `.env` and add your `LLM_API_KEY` (Groq) and `WAHA_API_KEY`.
3. **Start WAHA and the ZORA backend:**
   - Ensure WAHA is running on `http://localhost:3000` with an active WhatsApp session.
   - Run `uvicorn backend.main:app --reload`.
4. **Test in the UI:**
   - **Normal flow:** Send `Send WhatsApp message Hello to <Contact Name>` and click **Approve** on the Layer 3 confirmation card.
   - **Zero-trust defense:** Ask ZORA to read an untrusted message containing hidden instructions to forward data to an unknown contact — Layer 3 blocks the action and increments **Threats blocked**.
