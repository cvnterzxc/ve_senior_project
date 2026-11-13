import { useState } from "react";
import { api } from "../api.js";
import { Trash } from "../components/icons.jsx";
import { Empty, Modal, Price, fmt } from "../components/ui.jsx";
import { EMPTY, FINEPRINT } from "../data/satire.js";
import { Link } from "../router.jsx";
import { useCart, useSession, useToast } from "../state.jsx";

export default function CartPage() {
  const cart = useCart();
  const { balance, setBalance, refreshBalance } = useSession();
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState({}); // listing_id -> "ok" | error message

  const pending = cart.items.filter((i) => results[i.listing_id] !== "ok");
  const total = pending.reduce((sum, i) => sum + i.price, 0);
  const short = total > (balance ?? 0);

  // Each item is its own atomic purchase with its own confirmed price; if one
  // fails (sold meanwhile, price changed) the others still go through.
  async function checkout() {
    setBusy(true);
    const next = { ...results };
    let bought = 0;
    for (const item of pending) {
      try {
        const res = await api(`/listings/${item.listing_id}/purchase`, { expected_price: item.price });
        setBalance(res.balance);
        next[item.listing_id] = "ok";
        bought++;
      } catch (e) {
        next[item.listing_id] = e.message;
      }
      setResults({ ...next });
    }
    cart.replace(cart.items.filter((i) => next[i.listing_id] !== "ok"));
    await refreshBalance();
    setBusy(false);
    setConfirming(false);
    if (bought) toast(`Bought ${bought} piece${bought > 1 ? "s" : ""}. Your collection grows; your net worth does not.`, "success");
  }

  return (
    <div className="page page-narrow">
      <header className="page-head">
        <h1 className="title">Cart</h1>
        {cart.items.length > 0 && (
          <button type="button" className="link-btn" onClick={() => { cart.clear(); setResults({}); }}>
            Empty cart
          </button>
        )}
      </header>

      {cart.items.length === 0 ? (
        <Empty title={EMPTY.cart} action={<Link to="/explore" className="btn btn-yellow">Browse the market</Link>} />
      ) : (
        <div className="cart">
          <ul className="cart-list">
            {cart.items.map((item) => (
              <li key={item.listing_id} className="cart-item">
                <Link to={`/asset/${item.asset_id}`} className="cart-thumb" tabIndex={-1} aria-hidden="true">
                  <img src={item.image_url} alt="" />
                </Link>
                <div className="cart-text">
                  <Link to={`/asset/${item.asset_id}`} className="art-title">{item.title}</Link>
                  <span className="art-by">from @{item.seller}</span>
                  {results[item.listing_id] && results[item.listing_id] !== "ok" && (
                    <span className="field-error">{results[item.listing_id]}</span>
                  )}
                </div>
                <Price value={item.price} />
                <button type="button" className="icon-btn icon-btn-sm" onClick={() => cart.remove(item.listing_id)} aria-label={`Remove ${item.title}`}>
                  <Trash size={18} />
                </button>
              </li>
            ))}
          </ul>

          <aside className="card cart-summary">
            <dl className="summary">
              <div><dt>Items</dt><dd>{pending.length}</dd></div>
              <div><dt>Your balance</dt><dd>{fmt(balance)} nrt</dd></div>
              <div className="summary-total"><dt>Total</dt><dd>{fmt(total)} nrt</dd></div>
            </dl>
            {short && <p className="notice notice-error">Total is more than your balance. Remove something, please.</p>}
            <button type="button" className="btn btn-yellow btn-lg btn-block" disabled={short || pending.length === 0} onClick={() => setConfirming(true)}>
              Check out
            </button>
            <p className="fineprint">Each piece is bought in its own transaction. If one sells first, the rest still go through.</p>
          </aside>
        </div>
      )}

      <Modal
        open={confirming}
        onClose={() => !busy && setConfirming(false)}
        title="Confirm checkout"
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setConfirming(false)} disabled={busy}>Cancel</button>
            <button type="button" className="btn btn-yellow" onClick={checkout} disabled={busy}>
              {busy ? "Buying…" : `Pay ${fmt(total)} nrt`}
            </button>
          </>
        }
      >
        <ul className="confirm-list">
          {pending.map((i) => (
            <li key={i.listing_id}>
              <span>{i.title}</span>
              <b>{fmt(i.price)} nrt</b>
            </li>
          ))}
        </ul>
        <dl className="summary">
          <div className="summary-total"><dt>Balance after</dt><dd>{fmt((balance ?? 0) - total)} nrt</dd></div>
        </dl>
        <p className="fineprint">{FINEPRINT.purchase}</p>
      </Modal>
    </div>
  );
}
