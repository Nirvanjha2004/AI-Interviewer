import { Link } from "react-router";
import { AppShell } from "../components/Layout";

export function NotFoundPage() {
  return (
    <AppShell>
      <div className="empty-page rise">
        <p className="kicker sig">404</p>
        <h1 className="display-1">No page here.</h1>
        <p className="empty-page-text">The link may be old, or the page moved.</p>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <Link className="btn b-ink" to="/">Go home</Link>
          <Link className="btn b-line" to="/prepare">Start an interview</Link>
        </div>
      </div>
    </AppShell>
  );
}
