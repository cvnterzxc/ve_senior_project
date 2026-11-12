import { useEffect, useState } from "react";
import { api } from "../api.js";
import { ROLE_LABELS, useAuth } from "../auth.jsx";
import { Brand, Photo } from "../components/ui.jsx";
import { sampleArt } from "../data/sampleArt.js";
import { Link } from "../router.jsx";

const STEPS = [
  ["01", "Upload", "Each image is fingerprinted with SHA-256. An exact copy is rejected, so every piece is one of one."],
  ["02", "Trade", "Buy and sell with tokens. Payment and ownership move in a single transaction, or not at all."],
  ["03", "Provenance", "Every owner is on record, in a hash-chained ledger nobody can quietly rewrite."],
];

/** Tilted strip of photos joined edge to edge, looping forever behind the hero. */
function Ticker() {
  // Four copies: half the track must be wider than the screen for a seamless loop.
  const copies = [0, 1, 2, 3];
  return (
    <div className="ticker" aria-hidden="true">
      <div className="track">
        {copies.flatMap((c) => sampleArt.map((art) => <Photo key={`${c}-${art.id}`} art={art} />))}
      </div>
    </div>
  );
}

export default function Home() {
  const { user, status, error, config, retrySession, signOut } = useAuth();
  const [wallet, setWallet] = useState(null);
  const [walletError, setWalletError] = useState("");
  const [walletAttempt, setWalletAttempt] = useState(0);

  useEffect(() => {
    setWallet(null);
    setWalletError("");
    if (!user) return;
    const controller = new AbortController();
    api("/wallet", undefined, { signal: controller.signal })
      .then(setWallet)
      .catch((error) => {
        if (error.name !== "AbortError") setWalletError(error.message);
      });
    return () => controller.abort();
  }, [user, walletAttempt]);

  const signedIn = status === "authenticated";

  return (
    <div className="home">
      <section className="hero">
        <Ticker />

        <header className="topbar">
          <Brand />
          <div className="topbar-spacer" />
          {status === "loading" ? <span className="session-label" role="status">Checking your account…</span> : signedIn ? (
            <>
            <span className="session-label">@{user.nickname}</span>
            <button
              type="button"
              className="btn btn-ghost-dark"
              onClick={signOut}
            >
              Log out
            </button>
            </>
          ) : (
            <>
              <Link to="/login" className="topbar-link">Log in</Link>
              <Link to="/register" className="btn btn-yellow">Create account</Link>
            </>
          )}
        </header>

        <div className="hero-body">
          <h1 className="rise" style={{ "--d": 0 }}>nrt</h1>
          <p className="hero-sub rise" style={{ "--d": 1 }}>not a real token</p>
          <p className="hero-lead rise" style={{ "--d": 2 }}>
            A marketplace for original student art. Make sure to spend your useless time to make fake money in the process.
          </p>
          {status === "error" && <div className="account-notice" role="alert">
            <p>{error}</p>
            <button className="btn btn-yellow" type="button" onClick={retrySession}>Retry account check</button>
            <button className="btn btn-ghost-dark" type="button" onClick={signOut}>Log out</button>
          </div>}
          {signedIn && <section className="account-summary" aria-label="Your account">
            <p className="account-welcome">Welcome, {user.nickname}.</p>
            <p className="account-role">{ROLE_LABELS[user.role]}</p>
            <p className="account-permissions">{user.role === "admin"
              ? "Your account has administrative and moderation permissions."
              : user.role === "moderator"
                ? "Your account has content moderation permissions."
                : "Your personal account is active."}</p>
            <dl className="account-wallet"><div><dt>Your wallet balance</dt><dd>
              {wallet ? `${wallet.balance.toLocaleString()} nrt` : walletError ? "Unavailable" : "Loading…"}
            </dd></div></dl>
            {walletError && <div role="alert"><p>{walletError}</p><button className="btn btn-ghost-dark" type="button"
              onClick={() => setWalletAttempt((attempt) => attempt + 1)}>Retry balance</button></div>}
          </section>}
          {status === "guest" && (
            <div className="hero-cta rise" style={{ "--d": 3 }}>
              <Link to="/register" className="btn btn-yellow btn-lg">Start collecting</Link>
              <Link to="/login" className="btn btn-ghost-dark btn-lg">Log in</Link>
            </div>
          )}
          {!signedIn && config && <dl className="hero-meta rise" style={{ "--d": 4 }}>
            <div><dt>Starting tokens after email verification</dt><dd>{config.starting_balance.toLocaleString()} nrt</dd></div>
          </dl>}
        </div>
      </section>

      <section className="how" aria-label="How it works">
        {STEPS.map(([n, title, text]) => (
          <div key={n} className="how-step">
            <span className="how-n">{n}</span>
            <h2>{title}</h2>
            <p>{text}</p>
          </div>
        ))}
      </section>

      <footer className="site-foot">
        <span>Tokens are for this platform only and have no real-world value.</span>
        <span>nrt · Senior Project, Fall 2026</span>
      </footer>
    </div>
  );
}
