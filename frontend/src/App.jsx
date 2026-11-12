import Home from "./pages/Home.jsx";
import Login from "./pages/Login.jsx";
import Register from "./pages/Register.jsx";
import { useLocation } from "./router.jsx";
import { AuthProvider } from "./auth.jsx";

// TODO pages: Wallet (UC-03/04), Upload (UC-06), Collection (UC-11),
// Marketplace (UC-07..10), Asset history (UC-12), Admin (UC-13)
export default function App() {
  return <AuthProvider><Pages /></AuthProvider>;
}

function Pages() {
  const { path, search } = useLocation();

  if (path === "/login") return <Login key={search} search={search} />;
  if (path === "/register") return <Register />;
  return <Home />;
}
