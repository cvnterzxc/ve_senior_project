import { Link } from "../router.jsx";

export function Brand({ to = "/" }) {
  return (
    <Link to={to} className="brand" aria-label="nrt home">
      <img src="/nrt-icon.png" alt="" width="36" height="36" />
      <span>nrt</span>
    </Link>
  );
}

/** One photo in the ticker strip: square image, mono caption underneath. */
export function Photo({ art }) {
  return (
    <figure className="photo">
      <img src={art.src} alt={`${art.title} by @${art.creator}`} loading="lazy" draggable="false" />
      <figcaption>
        <span>@{art.creator}</span>
        <b>{art.price} nrt</b>
      </figcaption>
    </figure>
  );
}

export function Field({ label, hint, error, id, ...input }) {
  const describedBy = error ? `${id}-error` : hint ? `${id}-hint` : undefined;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} aria-invalid={error ? "true" : undefined} aria-describedby={describedBy} {...input} />
      {error ? (
        <p className="field-error" id={`${id}-error`}>{error}</p>
      ) : hint ? (
        <p className="field-hint" id={`${id}-hint`}>{hint}</p>
      ) : null}
    </div>
  );
}
