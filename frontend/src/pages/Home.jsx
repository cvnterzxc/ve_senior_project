import { SiteFooter } from "../components/AppShell.jsx";
import { Moon, Sun } from "../components/icons.jsx";
import { Brand, Photo } from "../components/ui.jsx";
import { sampleArt } from "../data/sampleArt.js";
import { Link } from "../router.jsx";
import { useTheme } from "../state.jsx";

const STEPS = [
  ["01", "Upload", "Every image is fingerprinted with SHA-256 the moment it lands. An exact copy is rejected, so each piece is unique."],
  ["02", "Trade", "Buy and sell with tokens. Payment and ownership move in a single database transaction, or not at all. No “pending” limbo, no bridges, no prayers."],
  ["03", "Provenance", "Every owner is on record in a hash-chained ledger nobody can quietly rewrite. Like a blockchain, minus the boiling oceans."],
];

const NOT = [
  ["Not a security", "We checked with nobody, but we’re confident."],
  ["Not an investment", "Tokens can’t be bought or cashed out. Number never goes up in dollars."],
];

/** Endless strip of prints behind the hero. */
function Ticker() {
  const copies = [0, 1, 2, 3];
  return (
    <div className="ticker" aria-hidden="true">
      <div className="track">
        {copies.flatMap((c) => sampleArt.map((art) => <Photo key={`${c}-${art.id}`} art={art} />))}
      </div>
    </div>
  );
}

export function ThemeToggle() {
  const { theme, toggle } = useTheme();
  return (
    <button
      type="button"
      className="icon-btn"
      onClick={toggle}
      aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
    >
      {theme === "dark" ? <Sun /> : <Moon />}
    </button>
  );
}

export default function Home() {
  return (
    <div className="landing">
      <header className="appbar appbar-plain">
        <div className="appbar-inner">
          <Brand />
          <div className="appbar-spacer" />
          <div className="appbar-actions">
            <ThemeToggle />
            <Link to="/login" className="btn btn-ghost hide-xs">Log in</Link>
            <Link to="/register" className="btn btn-yellow">Create account</Link>
          </div>
        </div>
      </header>

      <section className="landing-hero">
        <div className="page">
          <p className="mono-kicker rise" style={{ "--d": 0 }}>Student art · Can't be copied</p>
          <h1 className="display display-xl rise" style={{ "--d": 1 }}>
            {/* Every piece here is one of one. */}
            <span className="display-sub"> The money is not real though.</span>
          </h1>
          <p className="lead rise" style={{ "--d": 2 }}>
            nrt is a marketplace for original student art, traded with tokens worth exactly $0.00. Upload your
            work, collect your friends’, and enjoy all the thrill of a digital asset market at its finest.
          </p>
          <div className="btn-row rise" style={{ "--d": 3 }}>
            <Link to="/register" className="btn btn-yellow btn-xl">Start collecting</Link>
            <Link to="/login" className="btn btn-outline btn-xl">Log in</Link>
          </div>
        </div>
        <Ticker />
      </section>

      <section className="page how" aria-label="How it works">
        {STEPS.map(([n, title, text]) => (
          <div key={n} className="how-step">
            <span className="how-n">{n}</span>
            <h2>{title}</h2>
            <p>{text}</p>
          </div>
        ))}
      </section>

      <section className="page nots" aria-label="What nrt is not">
        <h2 className="title-md">A few things nrt is not.</h2>
        <div className="nots-grid">
          {NOT.map(([title, text]) => (
            <div key={title} className="card not-card">
              <b>{title}</b>
              <p className="muted">{text}</p>
            </div>
          ))}
        </div>
      </section>

      <SiteFooter />
    </div>
  );
}
