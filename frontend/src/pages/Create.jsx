import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { Check, Fingerprint, Image as ImageIcon, X } from "../components/icons.jsx";
import { Field, Hash, Spinner } from "../components/ui.jsx";
import { FINEPRINT } from "../data/satire.js";
import { Link, navigate } from "../router.jsx";

const TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"];
const MAX_BYTES = 10 * 1024 * 1024;

async function sha256Hex(file) {
  if (!window.crypto?.subtle) return null; // non-secure origin: the server checks on upload anyway
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function Steps({ step }) {
  const steps = ["Image & fingerprint", "Details", "Registered"];
  return (
    <ol className="steps">
      {steps.map((label, i) => {
        const n = i + 1;
        const state = n < step ? "done" : n === step ? "on" : "";
        return (
          <li key={label} className={state} aria-current={n === step ? "step" : undefined}>
            <span className="step-n">{n < step ? <Check size={16} /> : n}</span>
            {label}
          </li>
        );
      })}
    </ol>
  );
}

function FingerprintStatus({ check }) {
  if (check.state === "checking") {
    return (
      <div className="fp fp-checking" role="status">
        <span className="fp-icon"><Spinner /></span>
        <div>
          <b>Fingerprinting…</b>
          <p>Computing SHA-256 and comparing it with every registered piece.</p>
        </div>
      </div>
    );
  }
  if (check.state === "duplicate") {
    return (
      <div className="fp fp-dup" role="alert">
        <span className="fp-icon"><X size={20} /></span>
        <div>
          <b>Duplicate — already registered</b>
          <p>
            {check.match ? (
              <>
                This exact image is “<Link to={`/asset/${check.match.asset_id}`}>{check.match.title}</Link>”, owned by @
                {check.match.owner}.
              </>
            ) : (
              "This exact image is already on nrt."
            )}{" "}
            {FINEPRINT.duplicate}
          </p>
          {check.hash && <Hash value={check.hash} />}
        </div>
      </div>
    );
  }
  if (check.state === "unique") {
    return (
      <div className="fp fp-ok" role="status">
        <span className="fp-icon"><Check size={20} /></span>
        <div>
          <b>Unique — no match found</b>
          <p>This image has never been registered. It will be registered to you as its first owner.</p>
          {check.hash && <Hash value={check.hash} />}
        </div>
      </div>
    );
  }
  if (check.state === "error") {
    return <p className="notice notice-error" role="alert">{check.message}</p>;
  }
  return null;
}

export default function Create() {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [dims, setDims] = useState(null);
  const [check, setCheck] = useState({ state: "idle" });
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [asset, setAsset] = useState(null);
  const [dragging, setDragging] = useState(false);
  const input = useRef(null);

  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview]);

  async function choose(f) {
    if (!f) return;
    setError("");
    setAsset(null);
    if (!TYPES.includes(f.type)) {
      setCheck({ state: "error", message: "Upload a PNG, JPEG, WebP or GIF image." });
      return;
    }
    if (f.size > MAX_BYTES) {
      setCheck({ state: "error", message: "Images must be 10 MB or smaller. This isn’t a 4K screensaver marketplace." });
      return;
    }
    setFile(f);
    setPreview(URL.createObjectURL(f));
    setDims(null);
    if (!title) setTitle(f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").slice(0, 200));
    setCheck({ state: "checking" });
    try {
      const hash = await sha256Hex(f);
      if (!hash) return setCheck({ state: "unique", hash: null });
      const res = await api(`/assets/fingerprint/${hash}`);
      setCheck(res.registered ? { state: "duplicate", hash, match: res.match } : { state: "unique", hash });
    } catch (e) {
      setCheck({ state: "error", message: e.message });
    }
  }

  async function submit(e) {
    e.preventDefault();
    setTouched(true);
    if (!title.trim() || !description.trim() || !file) return;
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("image", file);
    form.append("title", title.trim());
    form.append("description", description.trim());
    try {
      setAsset(await api("/assets", form));
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      if (err.status === 409) {
        // Someone registered the same file between our pre-check and the upload.
        let match = null;
        if (check.hash) {
          try {
            match = (await api(`/assets/fingerprint/${check.hash}`)).match;
          } catch {
            /* show the generic duplicate message */
          }
        }
        setCheck({ state: "duplicate", hash: check.hash, match });
      } else setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    setFile(null);
    setPreview(null);
    setCheck({ state: "idle" });
    setTitle("");
    setDescription("");
    setTouched(false);
    setAsset(null);
    setError("");
  }

  const step = asset ? 3 : check.state === "unique" ? 2 : 1;

  if (asset) {
    return (
      <div className="page page-narrow">
        <h1 className="title">Register an original</h1>
        <Steps step={3} />
        <section className="registered">
          <div className="frame frame-lg" style={{ "--tilt": "-0.6deg" }}>
            <img src={asset.image_url} alt={asset.title} />
          </div>
          <div className="registered-text">
            <p className="mono-kicker">Registered · Owner #1</p>
            <h2 className="title-md">“{asset.title}” is officially one of one.</h2>
            <p className="lead">
              It’s yours. The fingerprint below is now on record, and nobody can register this exact file again.
              Congratulations on owning something, in the most technical sense.
            </p>
            <Hash value={asset.sha256} short={false} />
            <div className="btn-row">
              <button type="button" className="btn btn-yellow btn-lg" onClick={() => navigate(`/asset/${asset.id}?sell`)}>
                List it for sale
              </button>
              <Link to={`/asset/${asset.id}`} className="btn btn-outline btn-lg">View asset</Link>
              <button type="button" className="btn btn-ghost btn-lg" onClick={reset}>Register another</button>
            </div>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="page page-narrow">
      <h1 className="title">Register an original</h1>
      <Steps step={step} />

      {!file ? (
        <label
          className={`dropzone${dragging ? " over" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            choose(e.dataTransfer.files?.[0]);
          }}
        >
          <input ref={input} type="file" accept={TYPES.join(",")} className="sr-only" onChange={(e) => choose(e.target.files?.[0])} />
          <span className="dropzone-icon"><ImageIcon size={30} /></span>
          <b>Drop an image here, or click to choose</b>
          <span className="muted">PNG, JPEG, WebP or GIF · up to 10 MB</span>
          <span className="dropzone-note">
            <Fingerprint size={16} /> We hash it before anything else. Copies get caught right away.
          </span>
          {check.state === "error" && <p className="field-error">{check.message}</p>}
        </label>
      ) : (
        <>
          <div className="frame frame-xl">
            <img
              src={preview}
              alt="Selected artwork preview"
              onLoad={(e) => setDims([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])}
            />
          </div>
          <div className="file-row">
            <span className="muted">
              {file.name}
              {dims && ` · ${dims[0]}×${dims[1]}`}
            </span>
            <button type="button" className="link-btn" onClick={() => input.current ? input.current.click() : reset()}>
              Replace
            </button>
            <input ref={input} type="file" accept={TYPES.join(",")} className="sr-only" onChange={(e) => choose(e.target.files?.[0])} />
          </div>

          <FingerprintStatus check={check} />

          {check.state !== "duplicate" && (
            <form className="card form-card" onSubmit={submit} noValidate>
              <Field
                id="title"
                label="Title"
                optional={false}
                value={title}
                maxLength={200}
                onChange={(e) => setTitle(e.target.value)}
                error={touched && !title.trim() ? "Every masterpiece needs a name." : ""}
              />
              <Field
                id="description"
                as="textarea"
                rows={5}
                label="Description"
                optional={false}
                placeholder="What is it, how did you make it, and why is it worth exactly 0 dollars?"
                value={description}
                maxLength={5000}
                onChange={(e) => setDescription(e.target.value)}
                error={touched && !description.trim() ? "A description is required. “Gm” doesn’t count." : ""}
              />
              {error && <p className="notice notice-error" role="alert">{error}</p>}
              <div className="form-foot">
                <p className="fineprint">{FINEPRINT.unique}</p>
                <button className="btn btn-yellow btn-lg" disabled={busy || check.state === "checking"}>
                  {busy ? "Registering…" : "Register artwork"}
                </button>
              </div>
            </form>
          )}
          {check.state === "duplicate" && (
            <div className="btn-row">
              <button type="button" className="btn btn-yellow btn-lg" onClick={() => input.current?.click()}>
                Choose a different image
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
