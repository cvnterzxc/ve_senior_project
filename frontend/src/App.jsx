import { useEffect } from "react";
import AppShell from "./components/AppShell.jsx";
import { Empty, PageLoading } from "./components/ui.jsx";
import Admin from "./pages/Admin.jsx";
import Asset from "./pages/Asset.jsx";
import Cart from "./pages/Cart.jsx";
import Create from "./pages/Create.jsx";
import Explore from "./pages/Explore.jsx";
import Friends from "./pages/Friends.jsx";
import Home from "./pages/Home.jsx";
import Login from "./pages/Login.jsx";
import Profile from "./pages/Profile.jsx";
import Register from "./pages/Register.jsx";
import Wallet from "./pages/Wallet.jsx";
import { Link, match, navigate, useLocation } from "./router.jsx";
import { CartProvider, SessionProvider, ThemeProvider, ToastProvider, useSession } from "./state.jsx";

function Redirect({ to }) {
  useEffect(() => navigate(to, { replace: true }), [to]);
  return null;
}

function signedInPage(path, search) {
  if (path === "/explore") return <Explore />;
  if (path === "/friends") return <Friends />;
  if (path === "/create") return <Create />;
  if (path === "/wallet") return <Wallet />;
  if (path === "/cart") return <Cart />;
  if (path === "/me") return <Profile key="me" />;
  if (path === "/admin") return <Admin />;
  let m;
  if ((m = match("/asset/:id", path)) && /^\d+$/.test(m.id)) return <Asset key={m.id} id={m.id} search={search} />;
  if ((m = match("/u/:nickname", path))) return <Profile key={m.nickname} nickname={m.nickname} />;
  return (
    <div className="page page-narrow">
      <Empty title="404. This page was rug-pulled." action={<Link to="/explore" className="btn btn-yellow">Back to Explore</Link>}>
        Or it never existed, like most roadmaps.
      </Empty>
    </div>
  );
}

function Routes() {
  const { path, search } = useLocation();
  const { status } = useSession();

  useEffect(() => {
    const titles = { "/explore": "Explore", "/friends": "Friends", "/create": "Create", "/wallet": "Wallet", "/cart": "Cart", "/me": "My collection", "/admin": "Admin", "/login": "Log in", "/register": "Create account" };
    document.title = titles[path] ? `${titles[path]} · nrt` : "nrt · not a real token";
  }, [path]);

  if (status === "loading") return <PageLoading />;

  const authPage = path === "/login" || path === "/register";
  if (status === "anon") {
    if (path === "/login") return <Login key={search} search={search} />;
    if (path === "/register") return <Register />;
    if (path === "/") return <Home />;
    return <Redirect to={`/login?next=${encodeURIComponent(path + search)}`} />;
  }

  if (path === "/" || authPage) return <Redirect to="/explore" />;
  return <AppShell path={path}>{signedInPage(path, search)}</AppShell>;
}

export default function App() {
  return (
    <ThemeProvider>
      <SessionProvider>
        <CartProvider>
          <ToastProvider>
            <Routes />
          </ToastProvider>
        </CartProvider>
      </SessionProvider>
    </ThemeProvider>
  );
}
