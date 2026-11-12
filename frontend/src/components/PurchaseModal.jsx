import { useState } from "react";
import { api } from "../api.js";
import { FINEPRINT } from "../data/satire.js";
import { useCart, useSession } from "../state.jsx";
import { Modal, Price, fmt } from "./ui.jsx";

/**
 * FR-052: the buyer sees the price and their balance after, and confirms.
 * The confirmed price is sent along, so a price change in between is refused.
 */
export default function PurchaseModal({ open, onClose, listing, title, imageUrl, onDone }) {
  const { balance, setBalance } = useSession();
  const cart = useCart();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (!listing) return null;
  const after = (balance ?? 0) - listing.price;
  const short = after < 0;

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      const res = await api(`/listings/${listing.id}/purchase`, { expected_price: listing.price });
      setBalance(res.balance);
      cart.remove(listing.id);
      onDone?.(res);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={() => !busy && onClose()}
      title="Confirm purchase"
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="button" className="btn btn-yellow" onClick={confirm} disabled={busy || short}>
            {busy ? "Buying…" : `Buy for ${fmt(listing.price)} nrt`}
          </button>
        </>
      }
    >
      <div className="confirm-item">
        {imageUrl && <img src={imageUrl} alt="" />}
        <div>
          <b>{title}</b>
          <Price value={listing.price} />
        </div>
      </div>
      <dl className="summary">
        <div>
          <dt>Your balance</dt>
          <dd>{fmt(balance)} nrt</dd>
        </div>
        <div>
          <dt>Price</dt>
          <dd>− {fmt(listing.price)} nrt</dd>
        </div>
        <div className="summary-total">
          <dt>Balance after</dt>
          <dd className={short ? "neg" : ""}>{fmt(after)} nrt</dd>
        </div>
      </dl>
      {short && <p className="notice notice-error">Not enough tokens. Have you tried being an early investor?</p>}
      {error && <p className="notice notice-error" role="alert">{error}</p>}
      <p className="fineprint">{FINEPRINT.purchase}</p>
    </Modal>
  );
}
