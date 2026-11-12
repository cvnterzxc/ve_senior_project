import { useState } from "react";
import { api } from "../api.js";
import AuthLayout from "../components/AuthLayout.jsx";
import { Field } from "../components/ui.jsx";
import { Link, navigate } from "../router.jsx";
import { useSession } from "../state.jsx";

/** UC-02: password, then a 6-digit code sent by email (MFA). */
export default function Login({ search }) {
  const initialEmail = new URLSearchParams(search).get("email") ?? "";
  const justVerified = new URLSearchParams(search).has("verified");
  const next = new URLSearchParams(search).get("next");
  const { signIn } = useSession();

  const [step, setStep] = useState("password"); // password | code
  const [email, setEmail] = useState(initialEmail);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(fn) {
    setError("");
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const submitPassword = (e) => {
    e.preventDefault();
    run(async () => {
      await api("/auth/login", { email: email.trim(), password });
      setStep("code");
    });
  };

  const submitCode = (e) => {
    e.preventDefault();
    run(async () => {
      const data = await api("/auth/mfa", { email: email.trim(), code });
      signIn(data.access_token);
      // Only same-site paths, never an absolute URL from the query string.
      navigate(next && next.startsWith("/") && !next.startsWith("//") ? next : "/explore", { replace: true });
    });
  };

  return (
    <AuthLayout aside="Welcome back. Your collection is where you left it.">
      {step === "password" ? (
        <form onSubmit={submitPassword} noValidate>
          <p className="kicker">Log in</p>
          <h1 className="auth-title">Good to see you.</h1>
          <p className="auth-lead">Your collection is exactly where you left it, and worth exactly what it was.</p>
          {justVerified && (
            <p className="notice notice-ok" role="status">
              Email verified. Your wallet is open and your welcome tokens are in it. Log in to start.
            </p>
          )}
          <Field
            id="email"
            label="University email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoFocus={!initialEmail}
          />
          <Field
            id="password"
            label="Password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            autoFocus={Boolean(initialEmail)}
          />
          {error && <p className="notice notice-error" role="alert">{error}</p>}
          <button className="btn btn-yellow btn-lg btn-block" disabled={busy || !email || !password}>
            {busy ? "Checking…" : "Continue"}
          </button>
          <p className="auth-switch">
            New here? <Link to="/register">Create an account</Link>
          </p>
        </form>
      ) : (
        <form onSubmit={submitCode} noValidate>
          <p className="kicker">Step 2 of 2</p>
          <h1 className="auth-title">Check your email.</h1>
          <p className="auth-lead">
            We sent a 6-digit code to <b>{email.trim()}</b>. It expires in 15 minutes.
          </p>
          <Field
            id="code"
            label="Login code"
            className="code-input"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            autoFocus
          />
          {error && <p className="notice notice-error" role="alert">{error}</p>}
          <button className="btn btn-yellow btn-lg btn-block" disabled={busy || code.length !== 6}>
            {busy ? "Verifying…" : "Log in"}
          </button>
          <p className="auth-switch">
            <button
              type="button"
              className="link-btn"
              onClick={() => {
                setStep("password");
                setCode("");
                setError("");
              }}
            >
              ← Use a different account
            </button>
          </p>
        </form>
      )}
    </AuthLayout>
  );
}
