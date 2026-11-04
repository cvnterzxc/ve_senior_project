import { useEffect, useState } from "react";

export default function App() {
  const [api, setApi] = useState("checking…");

  useEffect(() => {
    fetch("/api/health")
      .then((r) => r.json())
      .then((d) => setApi(d.status))
      .catch(() => setApi("offline"));
  }, []);

  return (
    <main className="shell">
      <img src="/nrt-icon.png" alt="" width="72" height="72" />
      <h1>nrt</h1>
      <p className="tagline">not a real token</p>
      <p className={`status status-${api}`}>API: {api}</p>
      {/* TODO pages: Wallet (UC-03/04), Upload (UC-06), Collection (UC-11),
          Marketplace (UC-07..10), Asset history (UC-12), Admin (UC-13) */}
    </main>
  );
}
