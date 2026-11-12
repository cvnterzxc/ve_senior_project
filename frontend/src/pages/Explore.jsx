import { useEffect, useState } from "react";
import { qs } from "../api.js";
import { ListingCard, ListingRow } from "../components/ArtCard.jsx";
import { Grid, List, Plus, Search } from "../components/icons.jsx";
import { Empty, ErrorNote, Spinner } from "../components/ui.jsx";
import { EMPTY } from "../data/satire.js";
import { Link } from "../router.jsx";
import { useFetch } from "../state.jsx";

const VIEWS = [
  ["all", "All"],
  ["new", "New this week"],
  ["affordable", "I can afford"],
  ["friends", "Friends’ picks"],
];

const SORTS = [
  ["newest", "Newest"],
  ["price_asc", "Price: low to high"],
  ["price_desc", "Price: high to low"],
];

function readLayout() {
  try {
    return localStorage.getItem("nrt.layout") === "list" ? "list" : "grid";
  } catch {
    return "grid";
  }
}

export default function Explore() {
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [view, setView] = useState("all");
  const [sort, setSort] = useState("newest");
  const [layout, setLayout] = useState(readLayout);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    try {
      localStorage.setItem("nrt.layout", layout);
    } catch {
      /* fine */
    }
  }, [layout]);

  const { data, error, loading, reload } = useFetch(`/listings${qs({ q: debounced, view, sort })}`);
  const items = data?.items ?? [];

  const emptyText = debounced ? EMPTY.search : view === "friends" ? EMPTY.friendsPicks : EMPTY.explore;

  return (
    <div className="page">
        <section className="hero-x">
          <div className="hero-x-text">
            <p className="mono-kicker">Student art · Can't be copied</p>
            <h1 className="display">Spend your tokens</h1>
            <p className="lead">
              Each artwork is fingerprinted at upload, so no one can claim a copy. Browse, collect, and see
              who owned it before you. Unlike certain marketplaces, we store the actual picture, not a link to
              a link to a picture.
            </p>
            <Link to="/create" className="btn btn-yellow btn-xl">
              <Plus size={22} />
              Upload your art
            </Link>
          </div>
        </section>

        <section aria-label="Marketplace">
          <div className="toolbar">
            <label className="search">
              <Search size={22} />
              <span className="sr-only">Search titles or artists</span>
              <input
                type="search"
                placeholder="Search titles or artists"
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
            </label>
            <label className="select">
              <span className="sr-only">Sort</span>
              <select value={sort} onChange={(e) => setSort(e.target.value)}>
                {SORTS.map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </label>
          </div>

          <div className="filters">
            <div className="chips" role="tablist" aria-label="Filter listings">
              {VIEWS.map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  role="tab"
                  aria-selected={view === value}
                  className={`chip${view === value ? " on" : ""}`}
                  onClick={() => setView(value)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="layout-toggle" role="radiogroup" aria-label="Layout">
              <button type="button" role="radio" aria-checked={layout === "grid"} className={layout === "grid" ? "on" : ""} onClick={() => setLayout("grid")} aria-label="Grid">
                <Grid size={22} />
              </button>
              <button type="button" role="radio" aria-checked={layout === "list"} className={layout === "list" ? "on" : ""} onClick={() => setLayout("list")} aria-label="List">
                <List size={22} />
              </button>
            </div>
          </div>

          <p className="count" aria-live="polite">
            {loading ? <Spinner /> : `${items.length} artwork${items.length === 1 ? "" : "s"} listed`}
          </p>

          <ErrorNote error={error} onRetry={reload} />

          {!loading && !error && items.length === 0 ? (
            <Empty
              title={emptyText}
              action={
                <Link to="/create" className="btn btn-ghost">
                  Be the first to list something
                </Link>
              }
            />
          ) : layout === "grid" ? (
            <div className={`art-grid${loading ? " is-loading" : ""}`}>
              {items.map((l, i) => (
                <ListingCard key={l.id} listing={l} index={i} />
              ))}
            </div>
          ) : (
            <div className={`art-list${loading ? " is-loading" : ""}`}>
              {items.map((l) => (
                <ListingRow key={l.id} listing={l} />
              ))}
            </div>
          )}
        </section>
    </div>
  );
}
