import { useState } from "react";
import { api, qs } from "../api.js";
import { Send } from "../components/icons.jsx";
import { Coin, Empty, ErrorNote, Field, Modal, PageLoading, UserLink, dateTime, fmt } from "../components/ui.jsx";
import { EMPTY, FINEPRINT } from "../data/satire.js";
import { useFetch, useSession, useToast } from "../state.jsx";

const PAGE = 20;

const KIND_LABEL = {
  issuance: "Issued",
  transfer: "Transfer",
  purchase: "Purchase",
};

function describe(item) {
  if (item.kind === "issuance") {
    return item.initiated_by ? "Issued by an administrator" : "Welcome balance. Don’t spend it all in one place.";
  }
  const other = item.direction === "in" ? item.source : item.destination;
  const verb =
    item.kind === "purchase"
      ? item.direction === "in" ? "Sale to" : "Bought from"
      : item.direction === "in" ? "From" : "To";
  return (
    <>
      {verb} <UserLink user={other} />
    </>
  );
}

function TransferForm({ balance, onSent }) {
  const [recipient, setRecipient] = useState("");
  const [amount, setAmount] = useState("");
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();
  const value = Number(amount);

  async function start(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setPreview(await api("/transfers/preview", { recipient: recipient.trim().replace(/^@/, ""), amount: value }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      await api("/transfers/confirm", { transfer_id: preview.transfer_id });
      toast(`Sent ${fmt(preview.amount)} nrt to @${preview.recipient.nickname}. Generous, technically.`, "success");
      setPreview(null);
      setRecipient("");
      setAmount("");
      onSent();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <form className="card transfer" onSubmit={start} noValidate>
        <h2 className="h-section">Send tokens</h2>
        <Field id="recipient" label="Recipient" placeholder="@nickname" value={recipient} onChange={(e) => setRecipient(e.target.value)} autoComplete="off" />
        <Field
          id="amount"
          label="Amount"
          inputMode="numeric"
          placeholder="0"
          value={amount}
          onChange={(e) => setAmount(e.target.value.replace(/\D/g, "").slice(0, 12))}
          hint={balance !== null ? `Available: ${fmt(balance)} nrt` : undefined}
          error={value > (balance ?? Infinity) ? "That’s more than you have. Leverage isn’t a feature here." : ""}
        />
        {error && !preview && <p className="notice notice-error" role="alert">{error}</p>}
        <button className="btn btn-yellow btn-lg btn-block" disabled={busy || recipient.trim().length < 3 || !(value > 0) || value > (balance ?? Infinity)}>
          <Send size={18} /> {busy ? "Checking…" : "Review transfer"}
        </button>
      </form>

      <Modal
        open={Boolean(preview)}
        onClose={() => !busy && setPreview(null)}
        title="Confirm transfer"
        footer={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => setPreview(null)} disabled={busy}>Cancel</button>
            <button type="button" className="btn btn-yellow" onClick={confirm} disabled={busy}>
              {busy ? "Sending…" : `Send ${fmt(preview?.amount)} nrt`}
            </button>
          </>
        }
      >
        {preview && (
          <>
            <dl className="summary">
              <div><dt>To</dt><dd>@{preview.recipient.nickname}</dd></div>
              <div><dt>Amount</dt><dd>{fmt(preview.amount)} nrt</dd></div>
              <div><dt>Your balance</dt><dd>{fmt(preview.balance)} nrt</dd></div>
              <div className="summary-total"><dt>Balance after</dt><dd>{fmt(preview.balance_after)} nrt</dd></div>
            </dl>
            <p className="muted small">This confirmation expires at {new Date(preview.expires_at).toLocaleTimeString()}.</p>
            {error && <p className="notice notice-error" role="alert">{error}</p>}
            <p className="fineprint">{FINEPRINT.transfer}</p>
          </>
        )}
      </Modal>
    </>
  );
}

export default function Wallet() {
  const { balance, refreshBalance } = useSession();
  const [limit, setLimit] = useState(PAGE);
  const { data, error, loading, reload } = useFetch(`/wallet/history${qs({ limit })}`);

  return (
    <div className="page">
      <div className="wallet">
        <section className="wallet-main">
          <div className="balance-card">
            <p className="mono-kicker">Wallet balance</p>
            <p className="balance-big">
              <Coin size={40} />
              <span>{balance === null ? "—" : fmt(balance)}</span>
              <small>nrt</small>
            </p>
            <p className="balance-usd">≈ $0.00 USD · market value updated never</p>
          </div>

          <section aria-label="Transaction history">
            <h2 className="h-section">History</h2>
            <ErrorNote error={error} onRetry={reload} />
            {loading && !data ? (
              <PageLoading />
            ) : data?.items.length === 0 ? (
              <Empty title={EMPTY.history} />
            ) : (
              <>
                <ul className="ledger">
                  {data?.items.map((item) => (
                    <li key={`${item.id}-${item.direction}`}>
                      <span className={`ledger-kind kind-${item.kind}`}>{KIND_LABEL[item.kind] ?? item.kind}</span>
                      <div className="ledger-text">
                        <p>{describe(item)}</p>
                        <span className="muted small">
                          {dateTime(item.completed_at)} · <code title={item.hash}>#{item.hash.slice(0, 10)}</code>
                        </span>
                      </div>
                      <b className={`ledger-amt ${item.delta > 0 ? "pos" : "neg"}`}>
                        {item.delta > 0 ? "+" : "−"}
                        {fmt(Math.abs(item.delta))}
                      </b>
                    </li>
                  ))}
                </ul>
                {data && data.total > data.items.length && (
                  <button type="button" className="btn btn-outline btn-block" onClick={() => setLimit((l) => Math.min(l + PAGE, 100))} disabled={loading || limit >= 100}>
                    {limit >= 100 ? "Showing the latest 100" : "Show more"}
                  </button>
                )}
              </>
            )}
          </section>
        </section>

        <aside className="wallet-side">
          <TransferForm
            balance={balance}
            onSent={() => {
              refreshBalance();
              reload();
            }}
          />
          <div className="card note-card">
            <h2 className="h-section">How tokens work</h2>
            <p className="muted small">
              Every movement is a double-entry ledger record, chained by hash to the one before it. Tokens can’t
              be bought, sold for money, or withdrawn. They enter circulation only when an administrator issues
              them, which is more central bank than most coins will admit to.
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
