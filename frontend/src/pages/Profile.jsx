import { useState } from "react";
import { api } from "../api.js";
import { AssetCard } from "../components/ArtCard.jsx";
import { Plus } from "../components/icons.jsx";
import { Avatar, Empty, ErrorNote, PageLoading, timeAgo } from "../components/ui.jsx";
import { EMPTY } from "../data/satire.js";
import { Link } from "../router.jsx";
import { useFetch, useSession, useToast } from "../state.jsx";

/** "/me" (your collection, UC-11) and "/u/:nickname" (someone else's). */
export default function Profile({ nickname }) {
  const { user } = useSession();
  const toast = useToast();
  const self = !nickname || nickname === user.nickname;
  const { data, error, loading, reload } = useFetch(`/users/${encodeURIComponent(self ? user.nickname : nickname)}`);
  const [filter, setFilter] = useState("all");
  const [requested, setRequested] = useState(false);

  if (loading && !data) return <div className="page"><PageLoading /></div>;
  if (error) return <div className="page"><ErrorNote error={error} onRetry={reload} /></div>;

  const assets = data.assets.filter((a) =>
    filter === "listed" ? a.listing : filter === "created" ? a.creator.id === data.id : true
  );

  async function addFriend() {
    try {
      const res = await api("/friends", { nickname: data.nickname });
      setRequested(true);
      toast(res.status === "accepted" ? "You’re friends now." : "Friend request sent.");
      reload();
    } catch (e) {
      toast(e.message, "error");
    }
  }

  return (
    <div className="page">
      <header className="profile-head">
        <Avatar name={data.nickname} size={88} ring />
        <div className="profile-text">
          <p className="mono-kicker">{self ? "Your collection" : "Collector"}</p>
          <h1 className="title">@{data.nickname}</h1>
          <p className="muted">
            Joined {timeAgo(data.joined_at)} · owns {data.owned} · created {data.created}
          </p>
        </div>
        <div className="profile-actions">
          {self ? (
            <Link to="/create" className="btn btn-yellow btn-lg"><Plus size={20} /> Upload art</Link>
          ) : data.is_friend ? (
            <span className="tag tag-yellow">Friends</span>
          ) : (
            <button type="button" className="btn btn-outline btn-lg" onClick={addFriend} disabled={requested}>
              {requested ? "Request sent" : "Add friend"}
            </button>
          )}
        </div>
      </header>

      <div className="chips" role="tablist" aria-label="Filter collection">
        {[["all", "All"], ["listed", "Listed"], ["created", "Created by " + (self ? "me" : "them")]].map(([v, label]) => (
          <button key={v} type="button" role="tab" aria-selected={filter === v} className={`chip${filter === v ? " on" : ""}`} onClick={() => setFilter(v)}>
            {label}
          </button>
        ))}
      </div>

      {assets.length === 0 ? (
        <Empty
          title={self && filter === "all" ? EMPTY.collection : EMPTY.profile}
          action={self && <Link to="/explore" className="btn btn-ghost">Go shopping</Link>}
        />
      ) : (
        <div className="art-grid">
          {assets.map((a, i) => (
            <AssetCard key={a.id} asset={a} index={i} showStatus={self} />
          ))}
        </div>
      )}
    </div>
  );
}
