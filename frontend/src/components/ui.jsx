import { useEffect, useRef, useState } from "react";
import { Link } from "../router.jsx";
import { Check, Copy, X } from "./icons.jsx";

export function Brand({ to = "/", compact = false }) {
  return (
    <Link to={to} className="brand" aria-label="nrt home">
      <img src="/nrt-icon.png" alt="" width="40" height="40" />
      {!compact && <span>nrt</span>}
    </Link>
  );
}

/** The token glyph: a yellow coin with an ink diamond. */
export function Coin({ size = 18 }) {
  return (
    <svg className="coin" width={size} height={size} viewBox="0 0 20 20" aria-hidden="true">
      <circle cx="10" cy="10" r="10" fill="var(--yellow)" />
      <path d="M10 4.6 13.4 10 10 15.4 6.6 10Z" fill="var(--ink)" />
    </svg>
  );
}

export const fmt = (n) => (n ?? 0).toLocaleString("en-US");

export function Price({ value, size = "md" }) {
  return (
    <span className={`price price-${size}`}>
      <Coin size={size === "lg" ? 22 : 16} />
      <b>{fmt(value)}</b>
      <span className="price-unit">nrt</span>
    </span>
  );
}

const AVATAR_TONES = ["#8b98a5", "#3f4246", "#d9d3c7", "#c4704f", "#a9b59a", "#6f7fa6", "#b48ea8", "#d8b24a"];
const LIGHT_TONES = new Set(["#d9d3c7", "#a9b59a", "#d8b24a"]);

function toneFor(name = "") {
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return AVATAR_TONES[h % AVATAR_TONES.length];
}

export function initials(name = "") {
  const parts = name.replace(/[^A-Za-z0-9_]/g, "").split("_").filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return (name.slice(0, 2) || "?").toUpperCase();
}

export function Avatar({ name, size = 44, ring = false }) {
  const bg = toneFor(name);
  return (
    <span
      className={`avatar${ring ? " avatar-ring" : ""}`}
      style={{ width: size, height: size, background: bg, color: LIGHT_TONES.has(bg) ? "#2b2d2f" : "#fff", fontSize: size * 0.36 }}
      aria-hidden="true"
    >
      {initials(name)}
    </span>
  );
}

export function Field({ label, optional, hint, error, id, as = "input", ...input }) {
  const Tag = as;
  const describedBy = error ? `${id}-error` : hint ? `${id}-hint` : undefined;
  return (
    <div className="field">
      <label htmlFor={id}>
        {label}
        {optional !== undefined && <span className="field-req"> ({optional ? "optional" : "required"})</span>}
      </label>
      <Tag id={id} aria-invalid={error ? "true" : undefined} aria-describedby={describedBy} {...input} />
      {error ? (
        <p className="field-error" id={`${id}-error`}>{error}</p>
      ) : hint ? (
        <p className="field-hint" id={`${id}-hint`}>{hint}</p>
      ) : null}
    </div>
  );
}

export function Spinner({ label = "Loading" }) {
  return <span className="spinner" role="status" aria-label={label} />;
}

export function PageLoading() {
  return (
    <div className="page-loading">
      <Spinner />
    </div>
  );
}

export function Empty({ title, children, action }) {
  return (
    <div className="empty">
      <p className="empty-title">{title}</p>
      {children && <p className="empty-body">{children}</p>}
      {action}
    </div>
  );
}

export function ErrorNote({ error, onRetry }) {
  if (!error) return null;
  return (
    <div className="notice notice-error" role="alert">
      <span>{error.message ?? String(error)}</span>
      {onRetry && (
        <button type="button" className="link-btn" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Hash({ value, short = true }) {
  const [copied, setCopied] = useState(false);
  const text = short ? `${value.slice(0, 10)}…${value.slice(-8)}` : value;
  return (
    <button
      type="button"
      className="hash"
      title="Copy full SHA-256"
      onClick={() => {
        navigator.clipboard?.writeText(value).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 1400);
        });
      }}
    >
      <code>{text}</code>
      {copied ? <Check size={14} /> : <Copy size={14} />}
    </button>
  );
}

export function timeAgo(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  const units = [
    [60, "minute"],
    [3600, "hour"],
    [86400, "day"],
    [604800, "week"],
  ];
  for (let i = units.length - 1; i >= 0; i--) {
    const [secs, name] = units[i];
    if (s >= secs) {
      if (name === "week" && s > 604800 * 8) break;
      const n = Math.floor(s / secs);
      return `${n} ${name}${n > 1 ? "s" : ""} ago`;
    }
  }
  return new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

export function dateTime(iso) {
  return new Date(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

/** Accessible modal dialog built on <dialog>. */
export function Modal({ open, onClose, title, children, footer, tone }) {
  const ref = useRef(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className={`modal${tone ? ` modal-${tone}` : ""}`}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
    >
      {open && (
        <div className="modal-inner">
          <header className="modal-head">
            <h2>{title}</h2>
            <button type="button" className="icon-btn icon-btn-sm" onClick={onClose} aria-label="Close">
              <X size={18} />
            </button>
          </header>
          <div className="modal-body">{children}</div>
          {footer && <footer className="modal-foot">{footer}</footer>}
        </div>
      )}
    </dialog>
  );
}

export function UserLink({ user }) {
  if (!user?.nickname) return <span className="muted">system</span>;
  return (
    <Link to={`/u/${encodeURIComponent(user.nickname)}`} className="user-link">
      @{user.nickname}
    </Link>
  );
}

/** A sample print (landing page and auth panel), styled like the Explore polaroids. */
export function Photo({ art }) {
  return (
    <figure className="photo">
      <img src={art.src} alt={`${art.title} by @${art.creator}`} loading="lazy" draggable="false" />
      <figcaption>
        <b className="photo-title">{art.title}</b>
        <span className="photo-sub">
          <Coin size={14} />
          <b>{art.price} nrt</b>
          <span aria-hidden="true">·</span>
          <span>@{art.creator}</span>
        </span>
      </figcaption>
    </figure>
  );
}
