import { useState } from "react";
import { api } from "../api.js";
import { Empty, ErrorNote, Field, PageLoading, UserLink, dateTime, fmt } from "../components/ui.jsx";
import { useFetch, useSession, useToast } from "../state.jsx";

/** UC-13 (read-only monitor) + UC-05 (issue tokens). Admins only; the API enforces it too. */
export default function Admin() {
  const { user, refreshBalance } = useSession();
  const { data, error, loading, reload } = useFetch(user.role === "admin" ? "/admin/stats" : null);
  const [recipient, setRecipient] = useState("");
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  if (user.role !== "admin") {
    return (
      <div className="page page-narrow">
        <Empty title="Administrators only.">This is where the money printer lives, so the door is locked.</Empty>
      </div>
    );
  }
  if (loading && !data) return <div className="page"><PageLoading /></div>;

  async function issue(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api("/admin/issue", { recipient: recipient.trim().replace(/^@/, ""), amount: Number(amount) });
      toast(`Issued ${fmt(Number(amount))} nrt. Inflation is a later problem.`, "success");
      setRecipient("");
      setAmount("");
      reload();
      refreshBalance();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      setBusy(false);
    }
  }

  const tiles = data && [
    ["Tokens in circulation", fmt(data.circulation)],
    ["Active users", fmt(data.users)],
    ["Transactions", fmt(Object.values(data.transactions).reduce((a, b) => a + b, 0))],
    ["Active listings", `${fmt(data.active_listings.count)} · ${fmt(data.active_listings.total_price)} nrt`],
    ["Duplicate attempts", fmt(data.duplicate_attempts.count)],
    ["Ledger hash chain", data.chain_valid ? "Intact" : "BROKEN"],
  ];

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="mono-kicker">Administration</p>
          <h1 className="title">Economy monitor</h1>
        </div>
      </header>
      <ErrorNote error={error} onRetry={reload} />
      {data && (
        <>
          <div className="tiles">
            {tiles.map(([label, value]) => (
              <div key={label} className={`tile${label.startsWith("Ledger") && !data.chain_valid ? " tile-bad" : ""}`}>
                <span>{label}</span>
                <b>{value}</b>
              </div>
            ))}
          </div>
          {data.circulation !== data.held_by_users && (
            <p className="notice notice-error">Circulation ({fmt(data.circulation)}) and user balances ({fmt(data.held_by_users)}) disagree. Check the ledger.</p>
          )}

          <div className="admin-grid">
            <section className="card">
              <h2 className="h-section">Recent transactions</h2>
              <table className="table">
                <thead><tr><th>Kind</th><th>From</th><th>To</th><th className="num">Amount</th><th>When</th></tr></thead>
                <tbody>
                  {data.recent_transactions.map((t) => (
                    <tr key={t.id}>
                      <td><span className={`ledger-kind kind-${t.kind}`}>{t.kind}</span></td>
                      <td><UserLink user={t.source} /></td>
                      <td><UserLink user={t.destination} /></td>
                      <td className="num">{fmt(t.amount)}</td>
                      <td className="muted">{dateTime(t.completed_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>

            <aside className="admin-side">
              <form className="card" onSubmit={issue}>
                <h2 className="h-section">Issue tokens</h2>
                <Field id="issue-to" label="Recipient" placeholder="@nickname" value={recipient} onChange={(e) => setRecipient(e.target.value)} />
                <Field id="issue-amount" label="Amount" inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value.replace(/\D/g, "").slice(0, 12))} />
                <button className="btn btn-yellow btn-block" disabled={busy || recipient.trim().length < 3 || !(Number(amount) > 0)}>
                  {busy ? "Issuing…" : "Issue"}
                </button>
              </form>

              <section className="card">
                <h2 className="h-section">Duplicate attempts</h2>
                {data.duplicate_attempts.recent.length === 0 ? (
                  <p className="muted small">Nobody has tried to re-register someone else’s art. Yet.</p>
                ) : (
                  <ul className="dupes">
                    {data.duplicate_attempts.recent.map((d) => (
                      <li key={d.id}>
                        <UserLink user={{ nickname: d.nickname }} />
                        <code>{d.sha256.slice(0, 12)}…</code>
                        <span className="muted small">{dateTime(d.attempted_at)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
