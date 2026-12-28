import { UserButton } from "@clerk/react";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, ScrollRestoration } from "react-router";
import { useSession } from "../lib/session";
import { checkBackend } from "../lib/status";
import { CallbackMark } from "./CallbackMark";

/** Shared frame for every page: top bar, server-down banner, page, footer. */
export function Layout() {
  const { apiBaseUrl, provider, user, openAuth, signOut } = useSession();
  const [backendUp, setBackendUp] = useState(true);

  // Poll /health so a stopped backend shows a banner instead of silent failures.
  useEffect(() => {
    let alive = true;
    const probe = async () => {
      const up = await checkBackend(apiBaseUrl);
      if (alive) setBackendUp(up);
    };
    void probe();
    const id = window.setInterval(probe, backendUp ? 15000 : 4000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, [apiBaseUrl, backendUp]);

  return (
    <div className="site">
      <nav className="nav" aria-label="Main">
        <Link className="logo" to="/">
          <CallbackMark size={34} />
          Callback
        </Link>
        <div className="nav-links">
          <NavLink to="/prepare">Practice</NavLink>
          <NavLink to="/dashboard">Dashboard</NavLink>
        </div>
        <div className="nav-right">
          {user && provider === "clerk" ? (
            // Clerk's own menu: profile, connected Google account, sign out.
            <UserButton />
          ) : user ? (
            <span className="user-chip" title={user.email}>
              {user.email.split("@")[0]}
              <button type="button" className="link-btn" onClick={() => void signOut()}>
                Log out
              </button>
            </span>
          ) : (
            <button type="button" className="btn-line sm" onClick={() => openAuth("login")}>
              Log in
            </button>
          )}
          <Link className="btn-ink sm" to="/prepare">
            Start practice
          </Link>
        </div>
      </nav>

      {!backendUp && (
        <div className="status-banner" role="alert">
          Can't reach the Callback server at {apiBaseUrl}. Is the backend running?
          <button type="button" className="link-btn" onClick={() => void checkBackend(apiBaseUrl).then(setBackendUp)}>
            Try again
          </button>
        </div>
      )}

      <main>
        <Outlet />
      </main>

      <footer className="footer">
        <span className="logo">
          <CallbackMark size={24} />
          Callback
        </span>
        <span>Practice locally. Your notebook stays yours.</span>
      </footer>
      <ScrollRestoration />
    </div>
  );
}
