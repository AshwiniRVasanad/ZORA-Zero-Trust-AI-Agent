import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "zora_audit.db"
_LOCK = threading.Lock()

SECURITY_STATE: dict[str, Any] = {
    "firewall_active": True,
    "kill_switch": False,
    "approval_mode": "ask",
}


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT,
                session_id TEXT,
                ts_ms INTEGER,
                timestamp_str TEXT,
                channel TEXT,
                layer TEXT,
                verdict TEXT,
                severity TEXT,
                threat_type TEXT,
                risk_score INTEGER,
                reason TEXT,
                latency_ms INTEGER,
                raw_input TEXT,
                cleaned_text TEXT,
                decision_trail TEXT
            )
            """
        )
        conn.commit()


def log_audit_event(
    *,
    event_id: str,
    session_id: str = "",
    channel: str = "Agent",
    layer: str = "Agent",
    verdict: str = "CLEAN",
    severity: str = "info",
    threat_type: str = "none",
    risk_score: int = 10,
    reason: str = "",
    latency_ms: int = 4,
    raw_input: str = "",
    cleaned_text: str = "",
    decision_trail: list[str] | None = None,
) -> dict[str, Any]:
    init_db()
    ts_ms = int(time.time() * 1000)
    ts_str = time.strftime("%I:%M:%S %p")
    trail_json = json.dumps(decision_trail or [])

    with _LOCK, sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO audit_events (
                event_id, session_id, ts_ms, timestamp_str, channel, layer,
                verdict, severity, threat_type, risk_score, reason,
                latency_ms, raw_input, cleaned_text, decision_trail
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                session_id,
                ts_ms,
                ts_str,
                channel,
                layer,
                verdict,
                severity,
                threat_type,
                risk_score,
                reason,
                latency_ms,
                raw_input[:4000],
                cleaned_text[:4000],
                trail_json,
            ),
        )
        conn.commit()

    return {
        "id": event_id,
        "sessionId": session_id,
        "timestamp": ts_str,
        "tsMs": ts_ms,
        "channel": channel,
        "layer": layer,
        "verdict": verdict,
        "severity": severity,
        "threatType": threat_type,
        "riskScore": risk_score,
        "reason": reason,
        "latencyMs": latency_ms,
        "rawInput": raw_input,
        "cleanedText": cleaned_text,
        "decisionTrail": decision_trail or [],
    }


def fetch_recent_events(limit: int = 1000) -> list[dict[str, Any]]:
    init_db()
    with _LOCK, sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()

    results = []
    for r in rows:
        try:
            trail = json.loads(r["decision_trail"] or "[]")
        except Exception:
            trail = []
        results.append(
            {
                "id": r["event_id"] or f"EVT-{r['id']}",
                "sessionId": r["session_id"] or "",
                "timestamp": r["timestamp_str"] or "",
                "tsMs": r["ts_ms"] or 0,
                "channel": r["channel"] or "Agent",
                "layer": r["layer"] or "Agent",
                "verdict": r["verdict"] or "CLEAN",
                "severity": r["severity"] or "info",
                "threatType": r["threat_type"] or "none",
                "riskScore": r["risk_score"] or 10,
                "reason": r["reason"] or "",
                "latencyMs": r["latency_ms"] or 4,
                "rawInput": r["raw_input"] or "",
                "cleanedText": r["cleaned_text"] or "",
                "decisionTrail": trail,
            }
        )
    return results