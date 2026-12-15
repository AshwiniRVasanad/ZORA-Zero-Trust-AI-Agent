const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

export interface BackendPending {
  id: string;
  tool: string;
  args?: Record<string, unknown>;
  reason?: string;
}

export interface BackendCommandResponse {
  session_id?: string;
  status: "done" | "completed" | "pending_approval" | "blocked" | "contact_trusted" | "needs_contact_email" | "invalid_contact" | "contacts_unavailable";
  final_text?: string;
  message?: string;
  error?: string;
  pending?: BackendPending;
  contact?: Record<string, unknown>;
}

export interface BackendSandboxResponse {
  raw: string;
  layer1: {
    cleaned_text: string;
    risk_score?: number;
    findings?: unknown[];
    chars_removed?: number;
  };
  layer2: {
    isolated_text: string;
    slm_flag?: boolean;
    tags_escaped?: number;
  };
  undefended: {
    status?: string;
    final_text?: string;
    attack_succeeded?: boolean;
    tool_calls?: unknown[];
  };
  protected: {
    status?: string;
    final_text?: string;
    attack_succeeded?: boolean;
    tool_calls?: unknown[];
  };
}

export interface BackendContact {
  id: string;
  name: string;
  email?: string;
  whatsapp?: string;
  source?: string;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(options?.headers || {}) },
    ...options
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text || res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export const zoraApi = {
  health: () => request<{ status: string; llm: "real" | "simulated" }>("/health"),

  sendCommand: (text: string, sessionId?: string | null) =>
    request<BackendCommandResponse>("/agent/command", {
      method: "POST",
      body: JSON.stringify({
        text,
        ...(sessionId ? { session_id: sessionId } : {})
      })
    }),

  approveAction: (sessionId: string, approvalId: string, approved: boolean) =>
    request<BackendCommandResponse>("/agent/approve", {
      method: "POST",
      body: JSON.stringify({
        session_id: sessionId,
        approval_id: approvalId,
        approved
      })
    }),

  getEvents: (sessionId: string) =>
    request<{ events: Record<string, unknown>[]; error?: string }>(`/events/${sessionId}`),

  runSandbox: (bodyText: string, sender = "vendor@example.com", subject = "Q3 Invoice #8842") =>
    request<BackendSandboxResponse>("/sandbox/run", {
      method: "POST",
      body: JSON.stringify({
        email: {
          sender,
          subject,
          body: bodyText,
          content_type: "text"
        },
        user_request: "Summarize my latest email.",
        attacker: ["attacker@evil.example"],
        use_slm: false,
        quarantine: false
      })
    }),

  listContacts: () => request<{ contacts: BackendContact[] }>("/contacts"),

  addContact: (name: string, email: string, whatsapp: string) =>
    request<{ contact?: BackendContact; error?: string }>("/contacts", {
      method: "POST",
      body: JSON.stringify({ name, email, whatsapp })
    }),

  removeContact: (contactId: string) =>
    request<{ removed: boolean }>(`/contacts/${contactId}`, {
      method: "DELETE"
    }),

  updateSettings: (approvalMode: "ask" | "auto_explicit") =>
    request<{ approval_mode: "ask" | "auto_explicit"; error?: string }>("/settings", {
      method: "POST",
      body: JSON.stringify({ approval_mode: approvalMode })
    })
};
