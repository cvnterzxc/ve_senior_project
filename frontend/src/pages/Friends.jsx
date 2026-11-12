import { useState } from "react";
import { api } from "../api.js";
import { AssetCard } from "../components/ArtCard.jsx";
import { Plus, Search, X } from "../components/icons.jsx";
import { Avatar, Empty, ErrorNote, PageLoading, timeAgo } from "../components/ui.jsx";
import { EMPTY } from "../data/satire.js";
import { Link } from "../router.jsx";
import { useFetch, useToast } from "../state.jsx";

function AddFriend({ onDone, onCancel }) {
  const [nickname, setNickname] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await api("/friends", { nickname: nickname.trim().replace(/^@/, "") });
      toast(res.status === "accepted" ? "You’re friends now. Network effects!" : "Request sent. Now we wait.");
      onDone();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="add-friend" onSubmit={submit}>
      <label htmlFor="friend-nick" className="sr-only">Nickname</label>
      <div className="input-affix">
        <span>@</span>
        <input
          id="friend-nick"
          placeholder="nickname"
          value={nickname}
          onChange={(e) => setNickname(e.target.value)}
          autoFocus
          autoComplete="off"
        />
      </div>
      <button className="btn btn-yellow" disabled={busy || nickname.trim().length < 3}>
        {busy ? "Sending…" : "Send request"}
      </button>
      <button type="button" className="icon-btn icon-btn-sm" onClick={onCancel} aria-label="Cancel">
        <X size={18} />
      </button>
      {error && <p className="field-error add-friend-error" role="alert">{error}</p>}
    </form>
  );
}

function FriendPanel({ nickname }) {
  const { data, error, loading } = useFetch(`/users/${encodeURIComponent(nickname)}`);
  if (loading) return <PageLoading />;
  if (error) return <ErrorNote error={error} />;
  return (
    <div className="friend-panel">
      <header className="friend-panel-head">
        <Avatar name={data.nickname} size={64} />
        <div>
          <h2>@{data.nickname}</h2>
          <p className="muted">
            Owns {data.owned} · created {data.created} · joined {timeAgo(data.joined_at)}
          </p>
        </div>
        <Link to={`/u/${encodeURIComponent(data.nickname)}`} className="btn btn-ghost btn-sm">
          Profile
        </Link>
      </header>
      {data.assets.length === 0 ? (
        <Empty title={EMPTY.profile} />
      ) : (
        <div className="art-grid art-grid-sm">
          {data.assets.map((a, i) => (
            <AssetCard key={a.id} asset={a} index={i} />
          ))}
        </div>
      )}
    </div>
  );
}

export default function Friends() {
  const { data, error, loading, reload } = useFetch("/friends");
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const [selected, setSelected] = useState(null);
  const toast = useToast();

  async function act(fn, message) {
    try {
      await fn();
      if (message) toast(message);
      reload();
    } catch (e) {
      toast(e.message, "error");
    }
  }

  if (loading && !data) return <div className="page"><PageLoading /></div>;

  const term = q.trim().toLowerCase().replace(/^@/, "");
  const friends = (data?.friends ?? []).filter((f) => f.user.nickname.toLowerCase().includes(term));
  const current = selected ?? data?.friends?.[0]?.user.nickname ?? null;

  return (
    <div className="page">
      <div className="friends">
        <section className="friends-col" aria-label="Your friends">
          <header className="page-head">
            <h1 className="title">Friends</h1>
            {!adding && (
              <button type="button" className="btn btn-outline" onClick={() => setAdding(true)}>
                <Plus size={20} />
                Add
              </button>
            )}
          </header>

          {adding && <AddFriend onDone={() => { setAdding(false); reload(); }} onCancel={() => setAdding(false)} />}

          <label className="search search-md">
            <Search size={20} />
            <span className="sr-only">Search friends</span>
            <input type="search" placeholder="Search friends" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>

          <ErrorNote error={error} onRetry={reload} />

          {data?.incoming.map((r) => (
            <div key={r.id} className="request">
              <p>
                <b>@{r.user.nickname}</b> wants to be friends
              </p>
              <div className="request-actions">
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => act(() => api(`/friends/${r.id}`, null, { method: "DELETE" }))}>
                  Ignore
                </button>
                <button
                  type="button"
                  className="btn btn-yellow btn-sm"
                  onClick={() => act(() => api(`/friends/${r.id}/accept`, {}), `You and @${r.user.nickname} are friends now.`)}
                >
                  Accept
                </button>
              </div>
            </div>
          ))}

          {data?.outgoing.map((r) => (
            <div key={r.id} className="request request-out">
              <p>
                Waiting on <b>@{r.user.nickname}</b>
              </p>
              <button type="button" className="link-btn" onClick={() => act(() => api(`/friends/${r.id}`, null, { method: "DELETE" }), "Request withdrawn.")}>
                Cancel
              </button>
            </div>
          ))}

          {data && data.friends.length === 0 ? (
            <Empty title={EMPTY.friends}>Add someone by their nickname. They’ll see your request here.</Empty>
          ) : (
            <ul className="people">
              {friends.map((f) => (
                <li key={f.id}>
                  <button
                    type="button"
                    className={`person${current === f.user.nickname ? " on" : ""}`}
                    onClick={() => setSelected(f.user.nickname)}
                    aria-pressed={current === f.user.nickname}
                  >
                    <Avatar name={f.user.nickname} size={56} />
                    <span className="person-text">
                      <b>@{f.user.nickname}</b>
                      <span>
                        {f.user.owned} collected · {f.user.created} created
                      </span>
                    </span>
                  </button>
                </li>
              ))}
              {friends.length === 0 && term && <li className="muted people-none">No friend matches “{q}”.</li>}
            </ul>
          )}
        </section>

        <section className="friends-detail" aria-label="Friend's collection">
          {current ? <FriendPanel key={current} nickname={current} /> : (
            <Empty title="Pick a friend to see what they own.">Judging their taste is free.</Empty>
          )}
        </section>
      </div>
    </div>
  );
}
