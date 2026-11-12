import { useState } from "react";
import { api } from "../api.js";
import AuthLayout from "../components/AuthLayout.jsx";
import { Field } from "../components/ui.jsx";
import { Link } from "../router.jsx";
import { ROLE_LABELS, useAuth } from "../auth.jsx";

// Same rules as auth_service.register(); the server checks them again.
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const NICKNAME_RE = /^[A-Za-z0-9_]{3,50}$/;

function validate({ email, nickname, password, confirm }, domain) {
  const errors = {};
  if (!EMAIL_RE.test(email.trim())) errors.email = "Enter a valid email address.";
  else if (domain && !email.trim().toLowerCase().endsWith(`@${domain}`)) {
    errors.email = `Use your @${domain} email address.`;
  }
  if (!NICKNAME_RE.test(nickname)) errors.nickname = "3–50 letters, digits or _.";
  const bytes = new TextEncoder().encode(password).length;
  if (Array.from(password).length < 8) errors.password = "Use at least 8 characters.";
  else if (bytes > 72) errors.password = "This password is too long. Try fewer characters.";
  if (confirm !== password) errors.confirm = "Passwords don't match.";
  return errors;
}

/** UC-01: create a pending account, then confirm the emailed code. */
export default function Register() {
  const { config, configError, retryConfig } = useAuth();
  const [step, setStep] = useState("details"); // details | verify
  const [form, setForm] = useState({ email: "", nickname: "", password: "", confirm: "" });
  const [touched, setTouched] = useState(false);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [activatedUser, setActivatedUser] = useState(null);

  const errors = touched ? validate(form, config?.allowed_email_domain) : {};
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  async function run(fn) {
    setError("");
    setNotice("");
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const submitDetails = (e) => {
    e.preventDefault();
    setTouched(true);
    if (busy || !config || Object.keys(validate(form, config.allowed_email_domain)).length) return;
    run(async () => {
      await api("/auth/register", {
        email: form.email.trim(),
        nickname: form.nickname,
        password: form.password,
      }, { token: null });
      setStep("verify");
    });
  };

  const submitCode = (e) => {
    e.preventDefault();
    if (busy || code.length !== 6) return;
    run(async () => {
      const user = await api("/auth/verify", { email: form.email.trim(), code }, { token: null });
      setActivatedUser(user);
      setForm((form) => ({ ...form, password: "", confirm: "" }));
      setCode("");
      setStep("complete");
    });
  };

  if (step === "complete") {
    return (
      <AuthLayout aside="Your account is ready">
        <p className="kicker">Email verified</p>
        <h1 className="auth-title">Welcome, {activatedUser.nickname}.</h1>
        <div className="notice notice-ok" role="status">
          Your {ROLE_LABELS[activatedUser.role]} account is active. Your wallet has been created
          {config ? ` with ${config.starting_balance.toLocaleString()} starting nrt` : ""}.
        </div>
        <p className="auth-lead">Log in and complete the second verification step to access your account.</p>
        <Link className="btn btn-yellow btn-lg btn-block" to={`/login?email=${encodeURIComponent(activatedUser.email)}`}>
          Continue to login
        </Link>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout aside="Join the virtual economy">
      {step === "details" ? (
        <form onSubmit={submitDetails} noValidate aria-busy={busy}>
          <p className="kicker">Create account</p>
          <h1 className="auth-title">Start your collection</h1>
          {configError && <p className="notice notice-error" role="alert">
            {configError} <button type="button" className="link-btn" onClick={retryConfig}>Try again</button>
          </p>}
          <Field
            id="email"
            label="University email"
            type="email"
            autoComplete="email"
            value={form.email}
            onChange={set("email")}
            hint={config ? `Use your @${config.allowed_email_domain} address.` : "Loading registration requirements…"}
            error={errors.email}
            autoFocus
            disabled={busy}
            required
          />
          <Field
            id="nickname"
            label="Nickname"
            autoComplete="username"
            value={form.nickname}
            onChange={set("nickname")}
            hint="Shown on your art, e.g. @aliya_k"
            error={errors.nickname}
            disabled={busy}
            required
          />
          <Field
            id="password"
            label="Password"
            type="password"
            autoComplete="new-password"
            value={form.password}
            onChange={set("password")}
            hint="At least 8 characters."
            error={errors.password}
            disabled={busy}
            required
          />
          <Field
            id="confirm"
            label="Confirm password"
            type="password"
            autoComplete="new-password"
            value={form.confirm}
            onChange={set("confirm")}
            error={errors.confirm}
            disabled={busy}
            required
          />
          {error && <p className="notice notice-error" role="alert">{error}</p>}
          <button className="btn btn-yellow btn-lg btn-block" disabled={busy || !config}>
            {busy ? "Creating…" : "Create account"}
          </button>
          <p className="auth-fineprint">
            Tokens have no real-world value and can't be bought or cashed out.
          </p>
          <p className="auth-switch">
            Already have an account? <Link to="/login">Log in</Link>
          </p>
        </form>
      ) : (
        <form onSubmit={submitCode} noValidate aria-busy={busy}>
          <p className="kicker">Verify email</p>
          <h1 className="auth-title">One last step.</h1>
          <p className="auth-lead">
            We sent a 6-digit code to <b>{form.email.trim()}</b>. Enter it to activate your account
            and open your wallet.
          </p>
          <Field
            id="code"
            label="Verification code"
            className="code-input"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            autoFocus
            disabled={busy}
            required
          />
          {error && <p className="notice notice-error" role="alert">{error}</p>}
          {notice && <p className="notice notice-ok" role="status">{notice}</p>}
          <button className="btn btn-yellow btn-lg btn-block" disabled={busy || code.length !== 6}>
            {busy ? "Verifying…" : "Verify and continue"}
          </button>
          <p className="auth-switch">
            Didn't get it?{" "}
            <button
              type="button"
              className="link-btn"
              disabled={busy}
              onClick={() => run(async () => {
                  await api("/auth/register", {
                    email: form.email.trim(),
                    nickname: form.nickname,
                    password: form.password,
                  }, { token: null });
                  setCode("");
                  setNotice("A new code has been sent. Use the most recent code.");
                })}
            >
              Send a new code
            </button>
          </p>
          <p className="auth-switch"><button type="button" className="link-btn" disabled={busy} onClick={() => {
            setStep("details"); setCode(""); setError(""); setNotice("");
          }}>Change registration details</button></p>
        </form>
      )}
    </AuthLayout>
  );
}
