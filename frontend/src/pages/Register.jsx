import { useState } from "react";
import { api } from "../api.js";
import AuthLayout from "../components/AuthLayout.jsx";
import { Field } from "../components/ui.jsx";
import { Link, navigate } from "../router.jsx";

// Same rules as auth_service.register(); the server checks them again.
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const NICKNAME_RE = /^[A-Za-z0-9_]{3,50}$/;

function validate({ email, nickname, password, confirm }) {
  const errors = {};
  if (!EMAIL_RE.test(email.trim())) errors.email = "Enter a valid email address.";
  if (!NICKNAME_RE.test(nickname)) errors.nickname = "3–50 letters, digits or _.";
  const bytes = new TextEncoder().encode(password).length;
  if (bytes < 8 || bytes > 72) errors.password = "Use 8–72 characters.";
  if (confirm !== password) errors.confirm = "Passwords don't match.";
  return errors;
}

/** UC-01: create a pending account, then confirm the emailed code. */
export default function Register() {
  const [step, setStep] = useState("details"); // details | verify
  const [form, setForm] = useState({ email: "", nickname: "", password: "", confirm: "" });
  const [touched, setTouched] = useState(false);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const errors = touched ? validate(form) : {};
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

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

  const submitDetails = (e) => {
    e.preventDefault();
    setTouched(true);
    if (Object.keys(validate(form)).length) return;
    run(async () => {
      await api("/auth/register", {
        email: form.email.trim(),
        nickname: form.nickname,
        password: form.password,
      });
      setStep("verify");
    });
  };

  const submitCode = (e) => {
    e.preventDefault();
    run(async () => {
      await api("/auth/verify", { email: form.email.trim(), code });
      navigate(`/login?verified&email=${encodeURIComponent(form.email.trim())}`);
    });
  };

  return (
    <AuthLayout aside="Join the virtual economy">
      {step === "details" ? (
        <form onSubmit={submitDetails} noValidate>
          <p className="kicker">Create account</p>
          <h1 className="auth-title">Start your collection.</h1>
          <p className="auth-lead">Free welcome tokens on signup. No seed phrase to lose, no “wen moon.”</p>
          <Field
            id="email"
            label="University email"
            type="email"
            autoComplete="email"
            value={form.email}
            onChange={set("email")}
            hint="Only university addresses can register."
            error={errors.email}
            autoFocus
          />
          <Field
            id="nickname"
            label="Nickname"
            autoComplete="username"
            value={form.nickname}
            onChange={set("nickname")}
            hint="Shown on your art, e.g. @aliya_k"
            error={errors.nickname}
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
          />
          <Field
            id="confirm"
            label="Confirm password"
            type="password"
            autoComplete="new-password"
            value={form.confirm}
            onChange={set("confirm")}
            error={errors.confirm}
          />
          {error && <p className="notice notice-error" role="alert">{error}</p>}
          <button className="btn btn-yellow btn-lg btn-block" disabled={busy}>
            {busy ? "Creating…" : "Create account"}
          </button>
          <p className="auth-fineprint">
            Tokens have no real-world value and can’t be bought or cashed out. That’s not a bug, it’s the entire legal strategy.
          </p>
          <p className="auth-switch">
            Already have an account? <Link to="/login">Log in</Link>
          </p>
        </form>
      ) : (
        <form onSubmit={submitCode} noValidate>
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
          />
          {error && <p className="notice notice-error" role="alert">{error}</p>}
          <button className="btn btn-yellow btn-lg btn-block" disabled={busy || code.length !== 6}>
            {busy ? "Verifying…" : "Verify and continue"}
          </button>
          <p className="auth-switch">
            Didn't get it?{" "}
            <button
              type="button"
              className="link-btn"
              disabled={busy}
              onClick={() =>
                run(() =>
                  api("/auth/register", {
                    email: form.email.trim(),
                    nickname: form.nickname,
                    password: form.password,
                  })
                )
              }
            >
              Send a new code
            </button>
          </p>
        </form>
      )}
    </AuthLayout>
  );
}
