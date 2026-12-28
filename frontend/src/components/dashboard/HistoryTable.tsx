import { useRef, useState } from "react";
import { Link } from "react-router";
import { ArrowDown, ArrowUp, ArrowUpDown, MoreHorizontal, Search } from "lucide-react";
import { formatDate, verdictOf, verdictTone } from "../../lib/format";
import { useDismiss } from "../../lib/hooks";
import { InterviewSummary } from "../../lib/interviewApi";

type Filter = "all" | "hire" | "work";
type Sort = "date" | "desc" | "asc";

interface Props {
  items: InterviewSummary[];
  onDelete: (item: InterviewSummary) => void;
}

function RowMenu({ item, onDelete }: { item: InterviewSummary; onDelete: () => void }) {
  const [pos, setPos] = useState<{ right: number; top?: number; bottom?: number } | null>(null);
  const ref = useRef<HTMLDivElement>(null);
  const close = () => setPos(null);
  useDismiss(pos !== null, close, ref);
  const to = `/interviews/${encodeURIComponent(item.session_id)}`;

  return (
    <div ref={ref} style={{ display: "inline-block" }}>
      <button
        type="button"
        className="icon-btn"
        aria-label={`Actions for ${item.role_title}, ${formatDate(item.created_at)}`}
        aria-expanded={pos !== null}
        aria-haspopup="menu"
        onClick={(e) => {
          if (pos) return close();
          // Fixed position, so the menu is never clipped by the scrolling table.
          const b = e.currentTarget.getBoundingClientRect();
          const up = b.bottom + 190 > window.innerHeight;
          setPos({ right: Math.max(8, window.innerWidth - b.right), ...(up ? { bottom: window.innerHeight - b.top + 6 } : { top: b.bottom + 6 }) });
        }}
      >
        <MoreHorizontal size={18} aria-hidden="true" />
      </button>
      {pos && (
        <div className="pop" role="menu" style={{ position: "fixed", width: 220, padding: 6, textAlign: "left", right: pos.right, top: pos.top, bottom: pos.bottom, transformOrigin: pos.bottom ? "bottom right" : "top right" }}>
          <Link role="menuitem" className="menu-item" to={to} onClick={close}>Open debrief</Link>
          <Link role="menuitem" className="menu-item" to="/prepare" onClick={close}>Practise this role again</Link>
          <div className="menu-sep" />
          <button type="button" role="menuitem" className="menu-item danger" onClick={() => { close(); onDelete(); }}>Delete interview</button>
        </div>
      )}
    </div>
  );
}

/** Past interviews with search, a verdict filter and sorting by score. */
export function HistoryTable({ items, onDelete }: Props) {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [sort, setSort] = useState<Sort>("date");

  let rows = items.filter((r) => r.role_title.toLowerCase().includes(q.trim().toLowerCase()));
  if (filter === "hire") rows = rows.filter((r) => verdictTone(r.recommendation) === "good");
  if (filter === "work") rows = rows.filter((r) => verdictTone(r.recommendation) !== "good");
  if (sort !== "date") rows = [...rows].sort((a, b) => (sort === "desc" ? b.overall_score - a.overall_score : a.overall_score - b.overall_score));
  const SortIcon = sort === "date" ? ArrowUpDown : sort === "desc" ? ArrowDown : ArrowUp;

  return (
    <>
      <div className="toolbar">
        <h2 id="history-h" className="h-section" style={{ marginRight: "auto" }}>My interviews</h2>
        <div className="search">
          <Search size={16} color="var(--ink-3)" aria-hidden="true" />
          <label htmlFor="history-search" className="sr-only">Search interviews</label>
          <input id="history-search" className="field" type="search" placeholder="Search by role" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="seg" role="group" aria-label="Filter by verdict">
          {([["all", "All"], ["hire", "Hire"], ["work", "Needs work"]] as const).map(([k, label]) => (
            <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}>{label}</button>
          ))}
        </div>
      </div>
      <div className="table-box scroll">
        <table className="t" style={{ minWidth: 720 }}>
          <thead>
            <tr>
              <th scope="col" style={{ width: "38%" }}>Role</th>
              <th scope="col" style={{ width: "16%" }}>Date</th>
              <th scope="col" style={{ width: "14%" }} aria-sort={sort === "desc" ? "descending" : sort === "asc" ? "ascending" : "none"}>
                <button type="button" className="th-sort" onClick={() => setSort(sort === "date" ? "desc" : sort === "desc" ? "asc" : "date")}>
                  Score <SortIcon size={12} aria-hidden="true" />
                </button>
              </th>
              <th scope="col" style={{ width: "18%" }}>Verdict</th>
              <th scope="col" style={{ width: "14%" }}><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.session_id}>
                <th scope="row">
                  <Link to={`/interviews/${encodeURIComponent(r.session_id)}`} className="row-link">{r.role_title}</Link>
                  <div className="hint" style={{ marginTop: 3 }}>{r.turns_evaluated} answers graded</div>
                </th>
                <td><span className="mono" style={{ fontSize: 13, color: "var(--ink-2)" }}>{formatDate(r.created_at)}</span></td>
                <td>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <span className="mono" style={{ fontWeight: 500 }}>{r.overall_score.toFixed(1)}</span>
                    <span className="mini-bar"><i style={{ width: `${r.overall_score * 20}%` }} /></span>
                  </div>
                </td>
                <td><span className={`badge ${verdictTone(r.recommendation)}`}>{verdictOf(r.recommendation)}</span></td>
                <td style={{ textAlign: "right" }}><RowMenu item={r} onDelete={() => onDelete(r)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        {items.length === 0 && (
          <div className="empty">
            <div className="empty-title">No finished interviews yet.</div>
            <p className="hint" style={{ marginBottom: 16 }}>Finish one and its score and debrief show up here.</p>
            <Link className="btn b-ink btn-sm" to="/prepare">Start your first interview</Link>
          </div>
        )}
        {items.length > 0 && rows.length === 0 && (
          <div className="empty">
            <div className="empty-title">No interviews match.</div>
            <p className="hint" style={{ marginBottom: 16 }}>Try another search, or clear the filters.</p>
            <button type="button" className="btn b-line btn-sm" onClick={() => { setQ(""); setFilter("all"); }}>Clear filters</button>
          </div>
        )}
      </div>
    </>
  );
}
