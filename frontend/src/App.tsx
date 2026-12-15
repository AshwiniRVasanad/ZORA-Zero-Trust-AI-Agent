import { useEffect, useState } from "react";
import { LandingPage } from "./pages/LandingPage";
import { WorkspacePage } from "./pages/WorkspacePage";

const SESSION_KEY = "zora_operator_email";

export function App() {
  const [operatorEmail, setOperatorEmail] = useState<string | null>(() => {
    try {
      const params = new URLSearchParams(window.location.search);
      const callbackEmail = params.get("auth_email");
      if (callbackEmail && callbackEmail.includes("@")) {
        localStorage.setItem(SESSION_KEY, callbackEmail.trim());
        return callbackEmail.trim();
      }
      const saved = localStorage.getItem(SESSION_KEY);
      if (saved === "operator@zora.sec") {
        localStorage.removeItem(SESSION_KEY);
        return null;
      }
      return saved;
    } catch {
      return null;
    }
  });

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.has("auth_email") || params.has("auth_name") || params.has("auth_error")) {
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, []);

  const handleLogin = (email?: string) => {
    if (!email || !email.includes("@")) return;
    const resolved = email.trim();
    try {
      localStorage.setItem(SESSION_KEY, resolved);
    } catch {
      // ignore storage errors
    }
    setOperatorEmail(resolved);
  };

  const handleLogout = () => {
    try {
      localStorage.removeItem(SESSION_KEY);
    } catch {
      // ignore storage errors
    }
    setOperatorEmail(null);
  };

  if (operatorEmail) {
    return (
      <WorkspacePage
        userEmail={operatorEmail}
        onLogout={handleLogout}
      />
    );
  }

  return <LandingPage onLaunch={handleLogin} />;
}

export default App;
