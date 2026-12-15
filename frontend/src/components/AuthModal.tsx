import { useState, type FormEvent } from "react";

interface AuthModalProps {
  isOpen: boolean;
  onClose: () => void;
  onAuthenticated: (email: string) => void;
  isDark?: boolean;
}

export function AuthModal({
  isOpen,
  onClose,
  onAuthenticated,
  isDark = true
}: AuthModalProps) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState("");
  const [googleLoading, setGoogleLoading] = useState(false);

  if (!isOpen) return null;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !email.includes("@")) {
      setError("Enter a valid email address.");
      return;
    }
    if (password.length < 6) {
      setError("Password must be at least 6 characters.");
      return;
    }
    setError("");
    onAuthenticated(email.trim());
  };

  const handleGoogleAuth = () => {
    setError("");
    setGoogleLoading(true);
    const apiBase = import.meta.env.VITE_API_URL || "http://localhost:8000";
    window.location.href = apiBase + "/auth/google/login";
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="zora-auth-title"
      onClick={onClose}
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 60,
        display: "grid",
        placeItems: "center",
        padding: 20,
        background: isDark ? "rgba(3, 6, 13, 0.78)" : "rgba(15, 23, 42, 0.55)",
        backdropFilter: "blur(12px)",
        WebkitBackdropFilter: "blur(12px)"
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          position: "relative",
          width: "100%",
          maxWidth: 420,
          borderRadius: 18,
          border: "1px solid var(--cyan-border)",
          background: isDark ? "rgba(10, 16, 28, 0.96)" : "#ffffff",
          padding: "24px 26px 28px",
          color: "var(--text)",
          boxShadow: isDark
            ? "0 0 60px rgba(34, 211, 238, 0.22), 0 24px 48px rgba(0, 0, 0, 0.75)"
            : "0 20px 50px rgba(8, 145, 178, 0.18)",
          textAlign: "left"
        }}
      >
        <button
          type="button"
          onClick={onClose}
          aria-label="Close authentication modal"
          style={{
            position: "absolute",
            top: 14,
            right: 14,
            width: 30,
            height: 30,
            borderRadius: 8,
            border: "1px solid transparent",
            background: "transparent",
            color: "var(--muted)",
            fontSize: 18,
            lineHeight: 1,
            cursor: "pointer",
            display: "grid",
            placeItems: "center"
          }}
        >
          ×
        </button>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: 4,
            padding: 4,
            marginTop: 14,
            marginBottom: 24,
            borderRadius: 11,
            background: isDark ? "#05080f" : "#f1f5f9",
            border: "1px solid var(--line)"
          }}
        >
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError("");
            }}
            style={{
              height: 36,
              borderRadius: 8,
              border: "none",
              background: mode === "login" ? "var(--cyan)" : "transparent",
              color: mode === "login" ? "#041017" : "var(--muted)",
              fontFamily: "var(--font-ui)",
              fontSize: 13.5,
              fontWeight: 700,
              cursor: "pointer",
              transition: "all 0.2s ease",
              boxShadow: mode === "login" ? "0 0 18px rgba(34, 211, 238, 0.35)" : "none"
            }}
          >
            Log in
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("signup");
              setError("");
            }}
            style={{
              height: 36,
              borderRadius: 8,
              border: "none",
              background: mode === "signup" ? "var(--cyan)" : "transparent",
              color: mode === "signup" ? "#041017" : "var(--muted)",
              fontFamily: "var(--font-ui)",
              fontSize: 13.5,
              fontWeight: 700,
              cursor: "pointer",
              transition: "all 0.2s ease",
              boxShadow: mode === "signup" ? "0 0 18px rgba(34, 211, 238, 0.35)" : "none"
            }}
          >
            Sign up
          </button>
        </div>

        <h2
          id="zora-auth-title"
          style={{
            margin: "0 0 4px",
            fontFamily: "var(--font-cyber)",
            fontSize: 21,
            fontWeight: 800,
            letterSpacing: "0.02em",
            color: "var(--text)"
          }}
        >
          {mode === "login" ? "Welcome back" : "Create ZORA account"}
        </h2>
        <p
          style={{
            margin: "0 0 20px",
            fontSize: 13.5,
            color: "var(--muted)"
          }}
        >
          {mode === "login"
            ? "Log in to launch the platform."
            : "Set up your zero-trust agent workspace."}
        </p>

        <button
          type="button"
          disabled={googleLoading}
          onClick={handleGoogleAuth}
          style={{
            width: "100%",
            height: 44,
            borderRadius: 10,
            border: isDark ? "1px solid rgba(255, 255, 255, 0.14)" : "1px solid var(--line)",
            background: isDark ? "#f8fafc" : "#0f172a",
            color: isDark ? "#0f172a" : "#ffffff",
            fontFamily: "var(--font-ui)",
            fontSize: 14,
            fontWeight: 600,
            cursor: googleLoading ? "wait" : "pointer",
            opacity: googleLoading ? 0.75 : 1,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 10
          }}
        >
          <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
            <path
              fill="#EA4335"
              d="M12 10.2v3.9h5.5c-.2 1.3-1.5 3.8-5.5 3.8-3.3 0-6-2.7-6-6s2.7-6 6-6c1.9 0 3.1.8 3.8 1.5l2.6-2.5C16.7 3.3 14.6 2.4 12 2.4 6.7 2.4 2.4 6.7 2.4 12s4.3 9.6 9.6 9.6c5.5 0 9.2-3.9 9.2-9.4 0-.6-.1-1.1-.2-1.6H12z"
            />
            <path
              fill="#34A853"
              d="M3.5 7.6l3.2 2.3C7.6 7.8 9.6 6.4 12 6.4c1.9 0 3.1.8 3.8 1.5l2.6-2.5C16.7 3.3 14.6 2.4 12 2.4 8.3 2.4 5.1 4.5 3.5 7.6z"
            />
            <path
              fill="#FBBC05"
              d="M12 21.6c2.5 0 4.7-.8 6.3-2.3l-3-2.4c-.8.6-1.9 1-3.3 1-2.5 0-4.6-1.7-5.4-4l-3.2 2.5c1.6 3.1 4.8 5.2 8.6 5.2z"
            />
            <path
              fill="#4285F4"
              d="M21.2 12.2c0-.6-.1-1.1-.2-1.6H12v3.9h5.5c-.3 1.2-1 2.2-2.2 2.9l3 2.4c1.8-1.6 2.9-4.1 2.9-7.6z"
            />
          </svg>
          <span>{googleLoading ? "Redirecting to Google..." : "Continue with Google"}</span>
        </button>

        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 12,
            margin: "18px 0",
            fontSize: 12,
            color: "var(--muted)"
          }}
        >
          <span style={{ flex: 1, height: 1, background: "var(--line)" }} />
          <span>or use email</span>
          <span style={{ flex: 1, height: 1, background: "var(--line)" }} />
        </div>

        <form onSubmit={handleSubmit} style={{ display: "grid", gap: 14 }}>
          {mode === "signup" && (
            <div>
              <label
                htmlFor="zora-auth-name"
                style={{
                  display: "block",
                  fontSize: 12.5,
                  fontWeight: 600,
                  color: "var(--muted)",
                  marginBottom: 6
                }}
              >
                Full name
              </label>
              <input
                id="zora-auth-name"
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Alex Mercer"
                style={{
                  width: "100%",
                  height: 42,
                  padding: "0 14px",
                  borderRadius: 10,
                  border: "1px solid var(--line)",
                  background: isDark ? "#05080f" : "#f8fafc",
                  color: "var(--text)",
                  fontFamily: "var(--font-ui)",
                  fontSize: 14,
                  outline: "none"
                }}
              />
            </div>
          )}

          <div>
            <label
              htmlFor="zora-auth-email"
              style={{
                display: "block",
                fontSize: 12.5,
                fontWeight: 600,
                color: "var(--muted)",
                marginBottom: 6
              }}
            >
              Email
            </label>
            <input
              id="zora-auth-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              style={{
                width: "100%",
                height: 42,
                padding: "0 14px",
                borderRadius: 10,
                border: "1px solid var(--line)",
                background: isDark ? "#05080f" : "#f8fafc",
                color: "var(--text)",
                fontFamily: "var(--font-ui)",
                fontSize: 14,
                outline: "none"
              }}
            />
          </div>

          <div>
            <label
              htmlFor="zora-auth-password"
              style={{
                display: "block",
                fontSize: 12.5,
                fontWeight: 600,
                color: "var(--muted)",
                marginBottom: 6
              }}
            >
              Password
            </label>
            <input
              id="zora-auth-password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="At least 6 characters"
              style={{
                width: "100%",
                height: 42,
                padding: "0 14px",
                borderRadius: 10,
                border: "1px solid var(--line)",
                background: isDark ? "#05080f" : "#f8fafc",
                color: "var(--text)",
                fontFamily: "var(--font-ui)",
                fontSize: 14,
                outline: "none"
              }}
            />
          </div>

          {error && (
            <div
              style={{
                fontSize: 12.5,
                color: "var(--danger)",
                background: "var(--danger-soft)",
                border: "1px solid var(--danger-border)",
                borderRadius: 8,
                padding: "8px 12px"
              }}
            >
              {error}
            </div>
          )}

          <button
            type="submit"
            style={{
              marginTop: 4,
              width: "100%",
              height: 44,
              borderRadius: 10,
              border: "1px solid rgba(165, 243, 252, 0.7)",
              background: "var(--cyan)",
              color: "#041017",
              fontFamily: "var(--font-ui)",
              fontSize: 14.5,
              fontWeight: 800,
              cursor: "pointer",
              boxShadow: "0 0 26px rgba(34, 211, 238, 0.38)"
            }}
          >
            {mode === "login" ? "Log in" : "Create account"}
          </button>
        </form>
      </div>
    </div>
  );
}

