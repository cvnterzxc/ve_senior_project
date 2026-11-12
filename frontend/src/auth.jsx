import { createContext, useContext, useEffect, useState } from "react";
import { api, getToken, SESSION_EVENT, setToken } from "./api.js";

const AuthContext = createContext(null);

export const ROLE_LABELS = {
  user: "Regular User",
  admin: "Platform Administrator",
  moderator: "Moderator",
};

export function AuthProvider({ children }) {
  const [session, setSession] = useState({ user: null, status: getToken() ? "loading" : "guest", error: "" });
  const [config, setConfig] = useState(null);
  const [configError, setConfigError] = useState("");
  const [configAttempt, setConfigAttempt] = useState(0);
  const [sessionAttempt, setSessionAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setConfigError("");
    api("/auth/config", undefined, { token: null, signal: controller.signal })
      .then(setConfig)
      .catch((error) => {
        if (error.name !== "AbortError") setConfigError(error.message);
      });
    return () => controller.abort();
  }, [configAttempt]);

  useEffect(() => {
    const refresh = () => setSessionAttempt((attempt) => attempt + 1);
    const onStorage = (event) => {
      if (event.key === "nrt.token" || event.key === null) setToken(event.newValue);
    };
    window.addEventListener(SESSION_EVENT, refresh);
    window.addEventListener("focus", refresh);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(SESSION_EVENT, refresh);
      window.removeEventListener("focus", refresh);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setSession({ user: null, status: "guest", error: "" });
      return;
    }
    const controller = new AbortController();
    let expiryTimer;
    setSession({ user: null, status: "loading", error: "" });
    api("/auth/me", undefined, { token, signal: controller.signal })
      .then((user) => {
        if (controller.signal.aborted || token !== getToken()) return;
        setSession({ user, status: "authenticated", error: "" });
        // The backend establishes identity. The JWT expiry only schedules logout.
        const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
        const remaining = payload.exp * 1000 - Date.now();
        expiryTimer = window.setTimeout(() => {
          if (token === getToken()) setToken(null);
        }, Math.max(0, Math.min(remaining, 2_147_483_647)));
      })
      .catch((error) => {
        if (error.name === "AbortError" || token !== getToken()) return;
        setSession({ user: null, status: "error", error: error.message });
      });
    return () => {
      controller.abort();
      window.clearTimeout(expiryTimer);
    };
  }, [sessionAttempt]);

  return (
    <AuthContext.Provider value={{
      ...session,
      config,
      configError,
      retryConfig: () => setConfigAttempt((attempt) => attempt + 1),
      retrySession: () => setSessionAttempt((attempt) => attempt + 1),
      signIn: setToken,
      signOut: () => setToken(null),
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
