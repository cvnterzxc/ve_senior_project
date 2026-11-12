import { useState } from "react";
import { api } from "../api.js";
import { cartItem } from "../components/ArtCard.jsx";
import { Back, Cart, Check } from "../components/icons.jsx";
import PurchaseModal from "../components/PurchaseModal.jsx";
import { Avatar, Coin, ErrorNote, Hash, PageLoading, Price, UserLink, dateTime, fmt } from "../components/ui.jsx";
import { FINEPRINT } from "../data/satire.js";
import { navigate } from "../router.jsx";
import { useCart, useFetch, useSession, useToast } from "../state.jsx";

function SellForm({ asset, onDone, autoFocus }) {
  const listing = asset.listing;
  const [price, setPrice] = useState(listing ? String(listing.price) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();
  const value = Number(price);
  const valid = Number.isInteger(value) && value > 0;

  async function run(fn, message) {
    setBusy(true);
    setError("");
    try {
      await fn();
      toast(message);
      onDone();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      className="sell"
      onSubmit={(e) => {
        e.preventDefault();
        if (!valid) return;
        if (listing) run(() => api(`/listings/${listing.id}`, { price: value }, { method: "PATCH" }), "Price updated. The market remains unmoved.");
        else run(() => api("/listings", { asset_id: asset.id, price: value }), "Listed. Now refresh the page every four seconds like a pro.");
      }}
    >
      <label htmlFor="price" className="sell-label">{listing ? "Your listing" : "List for sale"}</label>
      <div className="sell-row">
        <div className="input-affix input-affix-lg">
          <input
            id="price"
            inputMode="numeric"
            placeholder="Price"
            value={price}
            onChange={(e) => setPrice(e.target.value.replace(/\D/g, "").slice(0, 12))}
            autoFocus={autoFocus}
          />
          <span>nrt</span>
        </div>
        <button className="btn btn-yellow btn-lg" disabled={busy || !valid || (listing && value === listing.price)}>
          {listing ? "Update price" : "List it"}
        </button>
      </div>
      {listing && (
        <button
          type="button"
          className="link-btn link-danger"
          disabled={busy}
          onClick={() => run(() => api(`/listings/${listing.id}`, null, { method: "DELETE" }), "Listing removed. Diamond hands.")}
        >
          Remove listing
        </button>
      )}
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      <p className="fineprint">{FINEPRINT.listing}</p>
    </form>
  );
}

function History({ items }) {
  return (
    <ol className="timeline">
      {[...items].reverse().map((h, i) => (
        <li key={i} className={i === 0 ? "current" : ""}>
          <Avatar name={h.owner.nickname} size={36} />
          <div>
            <p>
              <UserLink user={h.owner} />{" "}
              {h.event === "registered" ? "registered it" : <>bought it for <b>{fmt(h.price)} nrt</b></>}
              {i === 0 && <span className="tag tag-yellow">Current owner</span>}
            </p>
            <time dateTime={h.acquired_at}>{dateTime(h.acquired_at)}</time>
          </div>
        </li>
      ))}
    </ol>
  );
}

export default function Asset({ id, search }) {
  const { user } = useSession();
  const cart = useCart();
  const toast = useToast();
  const { data: asset, error, loading, reload } = useFetch(`/assets/${id}`);
  const [buying, setBuying] = useState(false);
  const wantsSell = new URLSearchParams(search).has("sell");

  if (loading && !asset) return <div className="page"><PageLoading /></div>;
  if (error) return <div className="page"><ErrorNote error={error} onRetry={reload} /></div>;

  const mine = asset.owner.id === user.id;
  const listing = asset.listing;
  const inCart = listing && cart.has(listing.id);
  const owners = new Set(asset.history.map((h) => h.owner.id)).size;

  return (
    <div className="page">
      <button type="button" className="back" onClick={() => (window.history.length > 1 ? window.history.back() : navigate("/explore"))}>
        <Back size={18} /> Back
      </button>
      <div className="asset">
        <div className="asset-art">
          <figure className="polaroid polaroid-lg" style={{ "--tilt": "-0.6deg" }}>
            <img className="polaroid-full" src={asset.image_url} alt={asset.title} />
            <figcaption className="polaroid-caption">
              <span className="polaroid-title">{asset.title}</span>
              <span className="polaroid-sub">
                {listing && (
                  <>
                    <span className="polaroid-price">
                      <Coin size={18} />
                      <b>{fmt(listing.price)} nrt</b>
                    </span>
                    <span className="polaroid-dot" aria-hidden="true">·</span>
                  </>
                )}
                <span>
                  {asset.owner.id === asset.creator.id ? "first owner" : `by @${asset.creator.nickname}`}
                </span>
              </span>
            </figcaption>
          </figure>
        </div>

        <div className="asset-info">
          <p className="mono-kicker">1 of 1 · {owners} owner{owners > 1 ? "s" : ""} so far</p>
          <h1 className="title">{asset.title}</h1>
          <div className="people-row">
            <div>
              <span className="label">Creator</span>
              <span className="who"><Avatar name={asset.creator.nickname} size={28} /><UserLink user={asset.creator} /></span>
            </div>
            <div>
              <span className="label">Owner</span>
              <span className="who"><Avatar name={asset.owner.nickname} size={28} /><UserLink user={asset.owner} /></span>
            </div>
          </div>

          <div className="card buy-card">
            {mine ? (
              <SellForm asset={asset} onDone={reload} autoFocus={wantsSell} />
            ) : listing ? (
              <>
                <span className="label">Price</span>
                <Price value={listing.price} size="lg" />
                <p className="fineprint">{FINEPRINT.price}</p>
                <div className="btn-row">
                  <button type="button" className="btn btn-yellow btn-lg" onClick={() => setBuying(true)}>
                    Buy now
                  </button>
                  <button
                    type="button"
                    className={`btn btn-outline btn-lg${inCart ? " on" : ""}`}
                    onClick={() => {
                      if (inCart) cart.remove(listing.id);
                      else {
                        cart.add(cartItem({ id: listing.id, price: listing.price, asset, seller: asset.owner }));
                        toast("Added to cart.");
                      }
                    }}
                  >
                    {inCart ? <><Check size={18} /> In cart</> : <><Cart size={18} /> Add to cart</>}
                  </button>
                </div>
              </>
            ) : (
              <>
                <span className="label">Not for sale</span>
                <p className="muted">@{asset.owner.nickname} isn’t selling. They might be emotionally attached, or just waiting for “the right buyer.”</p>
              </>
            )}
          </div>

          <section className="asset-section">
            <h2 className="h-section">About</h2>
            <p className="prose">{asset.description}</p>
          </section>

          <section className="asset-section">
            <h2 className="h-section">Fingerprint</h2>
            <p className="muted small">SHA-256 of the original file, taken at upload. An identical copy can never be registered again.</p>
            <Hash value={asset.sha256} short={false} />
          </section>

          <section className="asset-section">
            <h2 className="h-section">Ownership history</h2>
            <History items={asset.history} />
          </section>
        </div>
      </div>

      {listing && (
        <PurchaseModal
          open={buying}
          onClose={() => setBuying(false)}
          listing={listing}
          title={asset.title}
          imageUrl={asset.image_url}
          onDone={() => {
            setBuying(false);
            toast(`You own “${asset.title}” now. Tell absolutely everyone.`, "success");
            reload();
          }}
        />
      )}
    </div>
  );
}
