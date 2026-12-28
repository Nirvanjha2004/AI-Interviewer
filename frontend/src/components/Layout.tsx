import { ReactNode, useEffect, useState } from "react";
import { Outlet, ScrollRestoration, useLocation } from "react-router";
import { useSession } from "../lib/session";
import { checkBackend } from "../lib/status";
import { AppBar } from "./AppBar";
import { ToastProvider } from "./ui/Toast";

/** Root frame for every page: server-down banner, toasts, a soft page transition. */
export function Layout() {
  const { apiBaseUrl } = useSession();
  const { pathname } = useLocation();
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
    <ToastProvider>
      {!backendUp && (
        <div className="banner" role="alert">
          <span>Can't reach the Callback server at {apiBaseUrl}. Is the backend running?</span>
          <button type="button" className="btn b-line btn-sm" onClick={() => void checkBackend(apiBaseUrl).then(setBackendUp)}>
            Try again
          </button>
        </div>
      )}
      <div key={pathname} className="page-enter">
        <Outlet />
      </div>
      {/* A fresh page load has key "default" on every page: key by path then, so pages don't share a scroll spot. */}
      <ScrollRestoration getKey={(loc) => (loc.key === "default" ? loc.pathname : loc.key)} />
    </ToastProvider>
  );
}

/** App pages: the app bar above a centred column. */
export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="app">
      <AppBar />
      <main className="container app-main">{children}</main>
    </div>
  );
}
