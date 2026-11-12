import { sampleArt } from "../data/sampleArt.js";
import { ThemeToggle } from "../pages/Home.jsx";
import { Brand, Photo } from "./ui.jsx";

const STACK = [sampleArt[2], sampleArt[0], sampleArt[1]];

/** Split screen: ink brand panel with a few prints, form on the page background. */
export default function AuthLayout({ aside, children }) {
  return (
    <div className="auth">
      <aside className="auth-aside">
        <Brand />
        <div className="auth-aside-body">
          <div className="auth-stack" aria-hidden="true">
            {STACK.map((art) => (
              <Photo key={art.id} art={art} />
            ))}
          </div>
          <p className="auth-aside-title">{aside}</p>
          <p className="auth-aside-sub">not a real token · not real money · real art</p>
        </div>
      </aside>
      <main className="auth-main">
        <div className="auth-top">
          <span className="auth-brand-sm"><Brand /></span>
          <ThemeToggle />
        </div>
        <div className="auth-card">{children}</div>
      </main>
    </div>
  );
}
