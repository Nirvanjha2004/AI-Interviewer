import { useCallback, useEffect, useRef, useState } from "react";
import { Link, NavLink, useNavigate } from "react-router";
import { Bell, LayoutGrid, LogOut, Menu, Plus, Settings, UserRound, X } from "lucide-react";
import { displayName, initialsOf } from "../lib/auth";
import { formatWhen, verdictOf } from "../lib/format";
import { useDismiss } from "../lib/hooks";
import { fetchInterviews, fetchMemoryNotebook } from "../lib/interviewApi";
import { activitySeenAt, markActivitySeen } from "../lib/prefs";
import { useSession } from "../lib/session";
import { Logo } from "./ui/Logo";

interface Activity {
  key: string;
  text: string;
  at: number;
  to: string;
}

/** Recent interviews and notebook changes, newest first. */
function useActivity(enabled: boolean) {
  const { apiBaseUrl, token } = useSession();
  const [items, setItems] = useState<Activity[] | null>(null);
  const [error, setError] = useState(false);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      const [interviews, notebook] = await Promise.all([fetchInterviews(apiBaseUrl, token), fetchMemoryNotebook(apiBaseUrl, token)]);
      const list: Activity[] = [
        ...interviews.map((i) => ({
          key: `i-${i.session_id}`,
          text: `${i.role_title}: scored ${i.overall_score.toFixed(1)}, ${verdictOf(i.recommendation).toLowerCase()}`,
          at: i.created_at,
          to: `/interviews/${encodeURIComponent(i.session_id)}`,
        })),
        ...notebook.audit
          .filter((a) => a.op !== "IGNORE")
          .map((a) => ({ key: `a-${a.id}`, text: `Notebook: ${a.message}`, at: a.created_at, to: "/dashboard#notebook" })),
      ];
      setItems(list.sort((a, b) => b.at - a.at).slice(0, 6));
      setError(false);
    } catch {
      setError(true);
    }
  }, [apiBaseUrl, token]);

  useEffect(() => {
    if (enabled) void load();
  }, [enabled, load]);

  return { items, error, reload: load };
}

function ActivityMenu() {
  const [open, setOpen] = useState(false);
  const [seenAt, setSeenAt] = useState(activitySeenAt);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, close, ref);
  const { items, error, reload } = useActivity(true);
  const unread = (items ?? []).filter((i) => i.at > seenAt).length;

  const markRead = () => {
    const now = Date.now() / 1000;
    markActivitySeen(now);
    setSeenAt(now);
  };

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <button
        type="button"
        className="icon-btn"
        aria-label={unread ? `Activity, ${unread} new` : "Activity"}
        aria-expanded={open}
        onClick={() => {
          setOpen((v) => !v);
          if (!open) void reload();
        }}
      >
        <Bell size={19} strokeWidth={1.9} aria-hidden="true" />
      </button>
      {unread > 0 && <span className="unread-dot pop-in" aria-hidden="true" />}
      {open && (
        <div className="pop activity-pop" role="dialog" aria-label="Activity">
          <div className="activity-head">
            <strong>Activity</strong>
            <button type="button" className="btn b-ghost btn-sm" onClick={markRead} disabled={unread === 0}>Mark all read</button>
          </div>
          {error && <p className="activity-empty">Couldn't load your activity.</p>}
          {!error && items === null && (
            <div style={{ padding: 16, display: "grid", gap: 10 }}>
              <div className="skel" style={{ height: 14, width: "80%" }} />
              <div className="skel" style={{ height: 14, width: "60%" }} />
            </div>
          )}
          {!error && items?.length === 0 && <p className="activity-empty">Nothing yet. Finish an interview and it shows up here.</p>}
          {items?.map((n) => (
            <Link key={n.key} to={n.to} className="menu-item activity-item" onClick={close}>
              <span className="dot" style={{ marginTop: 6, background: n.at > seenAt ? "var(--signal)" : "var(--line)" }} />
              <span style={{ flex: 1, minWidth: 0 }}>
                <span className="activity-text">{n.text}</span>
                <span className="activity-when mono">{formatWhen(n.at)}</span>
              </span>
            </Link>
          ))}
          <Link to="/dashboard" className="menu-item activity-all" onClick={close}>See all interviews</Link>
        </div>
      )}
    </div>
  );
}

function AccountMenu() {
  const { user, provider, signOut, manageAccount } = useSession();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismiss(open, close, ref);
  if (!user) return null;

  return (
    <div ref={ref} style={{ position: "relative", marginLeft: 4 }}>
      <button type="button" className="icon-btn avatar-btn" aria-label="Account menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="avatar">{initialsOf(user)}</span>
      </button>
      {open && (
        <div className="pop account-pop" role="menu" aria-label="Account">
          <div className="account-who">
            <div style={{ fontWeight: 600, fontSize: 14 }}>{displayName(user)}</div>
            <div className="hint" style={{ marginTop: 2, overflow: "hidden", textOverflow: "ellipsis" }}>{provider === "clerk" ? "Signed in with Google" : user.email}</div>
          </div>
          <Link role="menuitem" className="menu-item" to="/dashboard" onClick={close}><LayoutGrid size={16} aria-hidden="true" />Dashboard</Link>
          <Link role="menuitem" className="menu-item" to="/settings" onClick={close}><Settings size={16} aria-hidden="true" />Settings &amp; privacy</Link>
          {manageAccount && (
            <button type="button" role="menuitem" className="menu-item" onClick={() => { close(); manageAccount(); }}>
              <UserRound size={16} aria-hidden="true" />Manage account
            </button>
          )}
          <div className="menu-sep" />
          <button
            type="button"
            role="menuitem"
            className="menu-item danger"
            onClick={async () => {
              close();
              await signOut();
              navigate("/");
            }}
          >
            <LogOut size={16} aria-hidden="true" />Sign out
          </button>
        </div>
      )}
    </div>
  );
}

const LINKS = [
  { to: "/dashboard", label: "Dashboard" },
  { to: "/prepare", label: "Practice" },
  { to: "/settings", label: "Settings" },
];

/** Top bar of the signed-in app pages. */
export function AppBar() {
  const { user, ready } = useSession();
  const [mobileOpen, setMobileOpen] = useState(false);
  const links = user ? LINKS : LINKS.filter((l) => l.to === "/prepare");

  return (
    <header className="appbar">
      <div className="container appbar-row">
        <Logo />
        <nav aria-label="App" className="hide-sm appbar-links">
          {links.map((l) => (
            <NavLink key={l.to} to={l.to} className={({ isActive }) => `nl ${isActive ? "active" : ""}`}>{l.label}</NavLink>
          ))}
        </nav>
        <div style={{ flex: 1 }} />
        <Link className="btn b-ink btn-sm hide-sm" to="/prepare" style={{ marginRight: 6 }}>
          <Plus size={14} strokeWidth={2.4} aria-hidden="true" />New interview
        </Link>
        {user ? (
          <>
            <ActivityMenu />
            <AccountMenu />
          </>
        ) : (
          ready && <Link className="nl hide-sm" to="/sign-in">Sign in</Link>
        )}
        <button type="button" className="icon-btn show-sm" aria-label={mobileOpen ? "Close menu" : "Open menu"} aria-expanded={mobileOpen} onClick={() => setMobileOpen((v) => !v)}>
          {mobileOpen ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
        </button>
      </div>
      {mobileOpen && (
        <nav aria-label="App" className="container mobile-menu rise-fast" onClick={() => setMobileOpen(false)}>
          {links.map((l) => (
            <NavLink key={l.to} to={l.to} className={({ isActive }) => `nl ${isActive ? "active" : ""}`}>{l.label}</NavLink>
          ))}
          {!user && <Link className="nl" to="/sign-in">Sign in</Link>}
          <Link className="btn b-ink" to="/prepare" style={{ marginTop: 8 }}>New interview</Link>
        </nav>
      )}
    </header>
  );
}
