import { useState } from "react";
import {
  DndContext, DragEndEvent, DragOverlay, KeyboardSensor, MouseSensor, TouchSensor, pointerWithin, rectIntersection, useDraggable, useDroppable, useSensor, useSensors,
  CollisionDetection, KeyboardCoordinateGetter,
} from "@dnd-kit/core";
import { formatMemoryScore, MemoryItem } from "../../lib/interviewApi";

export const CATEGORY_LABEL: Record<MemoryItem["category"], string> = {
  weak_area: "Weak area",
  communication_habit: "Delivery habit",
  verified_strength: "Strength",
};

const COLUMNS: { status: MemoryItem["status"]; title: string; dot: string; empty: string }[] = [
  { status: "active", title: "Working on", dot: "var(--signal)", empty: "Nothing to drill. Drag a note back here if it slips." },
  { status: "resolved", title: "Mastered", dot: "var(--good)", empty: "Drag a note here once you've nailed it." },
];

// Keyboard: Right/Down jumps to Mastered, Left/Up back to Working on (the default moves 25px a press).
const jumpToColumn: KeyboardCoordinateGetter = (event, { context }) => {
  const to = ["ArrowRight", "ArrowDown"].includes(event.code) ? "resolved" : ["ArrowLeft", "ArrowUp"].includes(event.code) ? "active" : null;
  const rect = to ? context.droppableRects.get(to) : undefined;
  if (!rect) return undefined;
  event.preventDefault();
  return { x: rect.left + 14, y: rect.top + 48 };
};

// Pointer first (feels exact with a mouse), then rectangles (keyboard and touch).
const collision: CollisionDetection = (args) => {
  const hits = pointerWithin(args);
  return hits.length > 0 ? hits : rectIntersection(args);
};

interface CardProps {
  m: MemoryItem;
  overlay?: boolean;
  onOpen?: () => void;
  activator?: { ref: (el: HTMLElement | null) => void; props: React.HTMLAttributes<HTMLButtonElement> };
}

function NoteCard({ m, overlay, onOpen, activator }: CardProps) {
  return (
    <div className={`note-card ${overlay ? "drag-overlay" : "lift"}`}>
      <button
        type="button"
        className="row-btn note-btn"
        onClick={onOpen}
        tabIndex={overlay ? -1 : 0}
        ref={activator?.ref}
        {...activator?.props}
        aria-describedby={overlay ? undefined : "notebook-dnd-help"}
      >
        <span className="note-top">
          <span style={{ fontWeight: 600, fontSize: 14 }}>{m.topic}</span>
          <span className="mono" style={{ fontSize: 12, color: "var(--ink-2)", flex: "none" }}>{formatMemoryScore(m.latest_score)}</span>
        </span>
        <span className="note-summary">{m.summary}</span>
        <span className="note-meta mono">
          <span>{CATEGORY_LABEL[m.category].toUpperCase()}</span>
          <span>SEEN {m.times_observed}×</span>
        </span>
      </button>
    </div>
  );
}

function DraggableNote({ m, onOpen }: { m: MemoryItem; onOpen: () => void }) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, isDragging } = useDraggable({ id: m.id, data: { status: m.status } });
  // The card stays put while its overlay follows the pointer; the button is the drag handle.
  const { role: _role, tabIndex: _tab, "aria-describedby": _desc, ...a11y } = attributes;
  return (
    <div ref={setNodeRef} style={{ touchAction: "manipulation" }} className={isDragging ? "dragging" : ""}>
      <NoteCard m={m} onOpen={onOpen} activator={{ ref: setActivatorNodeRef, props: { ...listeners, ...a11y, "aria-roledescription": "draggable note" } }} />
    </div>
  );
}

function Column({ status, title, dot, empty, items, onOpen, dragging }: (typeof COLUMNS)[number] & { items: MemoryItem[]; onOpen: (m: MemoryItem) => void; dragging: MemoryItem | null }) {
  const { setNodeRef, isOver } = useDroppable({ id: status });
  const valid = dragging !== null && dragging.status !== status;
  return (
    <div ref={setNodeRef} role="region" aria-label={title} className={`board-col dropzone ${isOver && valid ? "over" : ""} ${valid ? "valid" : ""}`}>
      <div className="board-col-head">
        <span className="dot" style={{ background: dot }} />
        <strong style={{ fontSize: 14 }}>{title}</strong>
        <span className="mono hint" style={{ fontSize: 12, marginLeft: "auto" }}>{items.length}</span>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {items.map((m) => <DraggableNote key={m.id} m={m} onOpen={() => onOpen(m)} />)}
        {items.length === 0 && <div className="empty-dashed">{empty}</div>}
      </div>
    </div>
  );
}

interface Props {
  memories: MemoryItem[];
  onMove: (m: MemoryItem, status: MemoryItem["status"]) => void;
  onOpen: (m: MemoryItem) => void;
}

/** The coaching notebook as two columns. Drag a note (mouse, touch, or Space + arrows) to change its status. */
export function NotebookBoard({ memories, onMove, onOpen }: Props) {
  const [activeId, setActiveId] = useState<string | null>(null);
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 6 } }),
    // Press and hold on touch, so a swipe still scrolls the page.
    useSensor(TouchSensor, { activationConstraint: { delay: 220, tolerance: 8 } }),
    // Space picks a note up; Enter stays free to open it.
    useSensor(KeyboardSensor, { coordinateGetter: jumpToColumn, keyboardCodes: { start: ["Space"], cancel: ["Escape"], end: ["Space", "Enter"] } })
  );
  const active = memories.find((m) => m.id === activeId) ?? null;

  const onDragEnd = (e: DragEndEvent) => {
    setActiveId(null);
    const m = memories.find((x) => x.id === e.active.id);
    const to = e.over?.id as MemoryItem["status"] | undefined;
    if (m && to && to !== m.status) onMove(m, to);
  };

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={collision}
      onDragStart={(e) => setActiveId(String(e.active.id))}
      onDragEnd={onDragEnd}
      onDragCancel={() => setActiveId(null)}
      accessibility={{
        announcements: {
          onDragStart: ({ active: a }) => `Picked up ${memories.find((m) => m.id === a.id)?.topic ?? "note"}.`,
          onDragOver: ({ over }) => (over ? `Over ${over.id === "resolved" ? "Mastered" : "Working on"}.` : "Not over a column."),
          onDragEnd: ({ over }) => (over ? `Dropped in ${over.id === "resolved" ? "Mastered" : "Working on"}.` : "Dropped back where it was."),
          onDragCancel: () => "Move cancelled.",
        },
      }}
    >
      <p id="notebook-dnd-help" className="sr-only">Press Enter to open the note. Press Space to pick it up, the arrow keys to move it to the other column, and Space again to drop it.</p>
      <div className="board">
        {COLUMNS.map((c) => (
          <Column key={c.status} {...c} items={memories.filter((m) => m.status === c.status)} onOpen={onOpen} dragging={active} />
        ))}
      </div>
      <DragOverlay dropAnimation={{ duration: 200, easing: "cubic-bezier(.2,.8,.2,1)" }}>
        {active ? <NoteCard m={active} overlay /> : null}
      </DragOverlay>
    </DndContext>
  );
}
