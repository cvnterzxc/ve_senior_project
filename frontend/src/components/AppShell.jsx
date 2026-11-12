import { useEffect, useRef, useState } from "react";
import { DISCLAIMER } from "../data/satire.js";
import { Link, navigate } from "../router.jsx";
import { useCart, useSession, useTheme } from "../state.jsx";
import { Cart, Grid, LogOut, Monitor, Moon, Plus, Shield, Sliders, Sun, User, Wallet } from "./icons.jsx";
import { Avatar, Brand, Coin, fmt } from "./ui.jsx";

const NAV = [
  ["/explore", "Explore"],
  ["/friends", "Friends"],
  ["/create", "Create"],
];

function ThemeSwitch() {
  const { pref, setPref } = useTheme();
  const options = [
    ["light", "Light", Sun],
    ["dark", "Dark", Moon],
    ["system", "Auto", Monitor],
  ];
  return (
    <div className="segmented" role="radiogroup" aria-label="Theme">
      {options.map(([value, label, Icon]) => (
        <button
          key={value}
          type="button"
          role="radio"
          aria-checked={pref === value}
          className={pref === value ? "on" : ""}
          onClick={() => setPref(value)}
        >
          <Icon size={16} />
          {label}
        </button>
      ))}
    </div>
  );
}

function SettingsMenu({ onClose }) {
  const { user, signOut } = useSession();
  const ref = useRef(null);

  useEffect(() => {
    const onDown = (e) => {
      if (!ref.current?.contains(e.target) && !e.target.closest("[data-menu-toggle]")) onClose();
    };
    const onKey = (e) => e.key === "Escape" && onClose();
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [onClose]);

  const item = (to, Icon, label) => (
    <Link to={to} className="menu-item" onClick={onClose}>
      <Icon size={18} />
      {label}
    </Link>
  );

  return (
    <div className="menu" ref={ref} role="menu">
      <div className="menu-user">
        <Avatar name={user.nickname} size={40} />
        <div>
          <b>@{user.nickname}</b>
          <span>{user.email}</span>
        </div>
      </div>
      <p className="menu-label">Appearance</p>
      <ThemeSwitch />
      <div className="menu-sep" />
      {item("/me", User, "My collection")}
      {item("/wallet", Wallet, "Wallet & history")}
      {user.role === "admin" && item("/admin", Shield, "Economy monitor")}
      <button
        type="button"
        className="menu-item"
        onClick={() => {
          signOut();
          navigate("/");
        }}
      >
        <LogOut size={18} />
        Log out
      </button>
    </div>
  );
}

export function SiteFooter() {
  return (
    <footer className="site-foot">
      <div className="site-foot-inner">
        <p>{DISCLAIMER}</p>
        <p className="site-foot-meta">
          <span>nrt · not a real token</span>
          <span>Senior Project · Fall 2026</span>
          <span>Brands mentioned on this site are fictional. The art is real.</span>
        </p>
      </div>
    </footer>
  );
}

export default function AppShell({ path, children }) {
  const { user, balance } = useSession();
  const { theme, toggle } = useTheme();
  const cart = useCart();
  const [menu, setMenu] = useState(false);

  useEffect(() => setMenu(false), [path]);

  const active = (to) => path === to || path.startsWith(to + "/");

  return (
    <div className="shell">
      <header className="appbar">
        <div className="appbar-inner">
          <Brand to="/explore" />
          <nav className="mainnav" aria-label="Main">
            {NAV.map(([to, label]) => (
              <Link key={to} to={to} className={`navpill${active(to) ? " on" : ""}`} aria-current={active(to) ? "page" : undefined}>
                {label}
              </Link>
            ))}
          </nav>
          <div className="appbar-spacer" />
          <div className="appbar-actions">
            <Link to="/wallet" className="balance-pill" title="Your balance. Worth exactly $0.00.">
              <Coin size={20} />
              <b>{balance === null ? "—" : fmt(balance)}</b>
            </Link>
            <button
              type="button"
              className="icon-btn hide-sm"
              onClick={toggle}
              aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              title={theme === "dark" ? "Light theme" : "Dark theme"}
            >
              {theme === "dark" ? <Sun /> : <Moon />}
            </button>
            <Link to="/cart" className="icon-btn" aria-label={`Cart, ${cart.items.length} items`}>
              <Cart />
              {cart.items.length > 0 && <span className="badge">{cart.items.length}</span>}
            </Link>
            <div className="menu-wrap">
              <button
                type="button"
                className={`icon-btn${menu ? " on" : ""}`}
                data-menu-toggle
                aria-haspopup="menu"
                aria-expanded={menu}
                aria-label="Settings"
                onClick={() => setMenu((m) => !m)}
              >
                <Sliders />
              </button>
              {menu && <SettingsMenu onClose={() => setMenu(false)} />}
            </div>
            <Link to="/me" className="avatar-link" aria-label="My collection">
              <Avatar name={user.nickname} size={44} ring />
            </Link>
          </div>
        </div>
      </header>

      <main className="main">{children}</main>

      <SiteFooter />

      {/* Phone: the three main sections move to a bottom bar. */}
      <nav className="tabbar" aria-label="Main">
        <Link to="/explore" className={active("/explore") ? "on" : ""}>
          <Grid size={22} />
          Explore
        </Link>
        <Link to="/create" className={`tabbar-create${active("/create") ? " on" : ""}`}>
          <Plus size={22} />
          Create
        </Link>
        <Link to="/friends" className={active("/friends") ? "on" : ""}>
          <User size={22} />
          Friends
        </Link>
      </nav>
    </div>
  );
}
