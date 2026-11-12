import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, getToken, setToken } from "./api.js";

/* ---------------- theme ---------------- */

const THEME_KEY = "nrt.theme";
const ThemeCtx = createContext(null);

function readPref() {
  try {
    const v = localStorage.getItem(THEME_KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

const systemDark = () => window.matchMedia("(prefers-color-scheme: dark)").matches;

/** Light / dark / follow the system. The choice is remembered on this device. */
export function ThemeProvider({ children }) {
  const [pref, setPref] = useState(readPref);
  const [sysDark, setSysDark] = useState(systemDark);
  const theme = pref === "system" ? (sysDark ? "dark" : "light") : pref;

  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => setSysDark(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#161719" : "#f7f7f5");
  }, [theme]);

  const choose = useCallback((next) => {
    setPref(next);
    try {
      if (next === "system") localStorage.removeItem(THEME_KEY);
      else localStorage.setItem(THEME_KEY, next);
    } catch {
      /* not remembered, still applied */
    }
  }, []);

  const value = useMemo(
    () => ({ pref, theme, setPref: choose, toggle: () => choose(theme === "dark" ? "light" : "dark") }),
    [pref, theme, choose]
  );
  return <ThemeCtx.Provider value={value}>{children}</ThemeCtx.Provider>;
}

export const useTheme = () => useContext(ThemeCtx);

/* ---------------- session ---------------- */

const SessionCtx = createContext(null);

export function SessionProvider({ children }) {
  const [token, setTok] = useState(getToken);
  const [user, setUser] = useState(null);
  const [balance, setBalance] = useState(null);
  const [status, setStatus] = useState(token ? "loading" : "anon"); // loading | ready | anon

  const refresh = useCallback(async () => {
    const me = await api("/auth/me");
    setUser(me);
    try {
      setBalance((await api("/wallet")).balance);
    } catch {
      setBalance(null); // e.g. an admin account without a wallet
    }
    setStatus("ready");
  }, []);

  const refreshBalance = useCallback(async () => {
    try {
      setBalance((await api("/wallet")).balance);
    } catch {
      /* keep the last known value */
    }
  }, []);

  const signOut = useCallback(() => {
    setToken(null);
    setTok(null);
    setUser(null);
    setBalance(null);
    setStatus("anon");
  }, []);

  useEffect(() => {
    if (!token) return;
    refresh().catch(signOut);
  }, [token, refresh, signOut]);

  useEffect(() => {
    window.addEventListener("nrt:signed-out", signOut);
    return () => window.removeEventListener("nrt:signed-out", signOut);
  }, [signOut]);

  const signIn = useCallback((accessToken) => {
    setToken(accessToken);
    setStatus("loading");
    setTok(accessToken);
  }, []);

  const value = useMemo(
    () => ({ status, user, balance, setBalance, refresh, refreshBalance, signIn, signOut }),
    [status, user, balance, refresh, refreshBalance, signIn, signOut]
  );
  return <SessionCtx.Provider value={value}>{children}</SessionCtx.Provider>;
}

export const useSession = () => useContext(SessionCtx);

/* ---------------- cart ---------------- */

// The cart lives in this browser only. Each checkout item is still bought in
// its own atomic purchase on the server, with its own confirmed price.
const CartCtx = createContext(null);

export function CartProvider({ children }) {
  const { user } = useSession();
  const key = user ? `nrt.cart.${user.id}` : null;
  const [items, setItems] = useState([]);

  useEffect(() => {
    if (!key) return setItems([]);
    try {
      setItems(JSON.parse(localStorage.getItem(key) || "[]"));
    } catch {
      setItems([]);
    }
  }, [key]);

  const save = useCallback(
    (next) => {
      setItems(next);
      try {
        if (key) localStorage.setItem(key, JSON.stringify(next));
      } catch {
        /* cart just won't persist */
      }
    },
    [key]
  );

  const value = useMemo(
    () => ({
      items,
      has: (listingId) => items.some((i) => i.listing_id === listingId),
      add: (item) => !items.some((i) => i.listing_id === item.listing_id) && save([...items, item]),
      remove: (listingId) => save(items.filter((i) => i.listing_id !== listingId)),
      clear: () => save([]),
      replace: save,
    }),
    [items, save]
  );
  return <CartCtx.Provider value={value}>{children}</CartCtx.Provider>;
}

export const useCart = () => useContext(CartCtx);

/* ---------------- toasts ---------------- */

const ToastCtx = createContext(null);

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const nextId = useRef(1);

  const push = useCallback((message, tone = "default") => {
    const id = nextId.current++;
    setToasts((t) => [...t, { id, message, tone }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4200);
  }, []);

  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.tone}`}>
            {t.message}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);

/* ---------------- data fetching ---------------- */

/** Fetch `path` whenever it changes. `path = null` skips the request. */
export function useFetch(path) {
  const [state, setState] = useState({ data: null, error: null, loading: Boolean(path) });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!path) return;
    let live = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    api(path)
      .then((data) => live && setState({ data, error: null, loading: false }))
      .catch((error) => live && setState({ data: null, error, loading: false }));
    return () => {
      live = false;
    };
  }, [path, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  const setData = useCallback((fn) => setState((s) => ({ ...s, data: typeof fn === "function" ? fn(s.data) : fn })), []);
  return { ...state, reload, setData };
}
