import { useState } from "react";
import {
  closestCenter, DndContext, DragEndEvent, DragOverlay, DragStartEvent, KeyboardSensor, PointerSensor, useSensor, useSensors,
} from "@dnd-kit/core";
import { arrayMove, SortableContext, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { ChevronDown, ChevronUp, GripVertical, Info, X } from "lucide-react";
import { CoreQuestion } from "../../lib/interviewApi";

/** A question plus its index in the plan the server sent, so the new order can be saved. */
export interface OrderedQuestion extends CoreQuestion {
  key: number;
}

interface CardProps {
  q: OrderedQuestion;
  num: number;
  first?: boolean;
  last?: boolean;
  open?: boolean;
  onlyOne?: boolean;
  overlay?: boolean;
  onMove?: (delta: number) => void;
  onToggle?: () => void;
  onRemove?: () => void;
  handle?: React.HTMLAttributes<HTMLButtonElement>;
}

function QuestionCard({ q, num, first, last, open, onlyOne, overlay, onMove, onToggle, onRemove, handle }: CardProps) {
  return (
    <div className={`q-card ${overlay ? "drag-overlay" : "lift"}`}>
      <button type="button" className="drag-handle" aria-label={`Drag to reorder: ${q.topic}`} {...handle}>
        <GripVertical size={16} aria-hidden="true" />
      </button>
      <span className="mono q-num">{String(num).padStart(2, "0")}</span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="q-topic">{q.topic}</div>
        <div className="q-text">{q.question}</div>
        {open && (
          <div className="q-rubric rise-fast">
            <div className="kicker" style={{ marginBottom: 8 }}>What a strong answer covers</div>
            {q.rubric_bullets.length > 0 ? (
              <ul>{q.rubric_bullets.map((b) => <li key={b}>{b}</li>)}</ul>
            ) : (
              <p className="hint">No rubric for this one: answer with a concrete example and a result.</p>
            )}
            {q.resume_anchor && <p className="hint" style={{ marginTop: 8 }}>From your resume: {q.resume_anchor}</p>}
          </div>
        )}
      </div>
      {!overlay && (
        <div className="q-actions">
          <button type="button" className="icon-btn sm" aria-label={`Move up: ${q.topic}`} onClick={() => onMove?.(-1)} disabled={first}><ChevronUp size={16} aria-hidden="true" /></button>
          <button type="button" className="icon-btn sm" aria-label={`Move down: ${q.topic}`} onClick={() => onMove?.(1)} disabled={last}><ChevronDown size={16} aria-hidden="true" /></button>
          <button type="button" className="icon-btn sm" aria-label={`What a strong answer covers: ${q.topic}`} aria-expanded={open} onClick={onToggle}><Info size={16} aria-hidden="true" /></button>
          <span className="tip">
            <button type="button" className="icon-btn sm" aria-label={`Remove: ${q.topic}`} onClick={onRemove} disabled={onlyOne}><X size={16} aria-hidden="true" /></button>
            {onlyOne && <span className="tip-b">Keep at least one question</span>}
          </span>
        </div>
      )}
    </div>
  );
}

function SortableQuestion(props: Omit<CardProps, "handle">) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: props.q.key });
  return (
    <li ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }} className={isDragging ? "q-placeholder" : ""}>
      <QuestionCard {...props} handle={{ ...attributes, ...listeners }} />
    </li>
  );
}

interface ListProps {
  items: OrderedQuestion[];
  onChange: (items: OrderedQuestion[]) => void;
}

/** The prep sheet's questions: drag (mouse, touch or keyboard) or use the arrows to reorder. */
export function QuestionList({ items, onChange }: ListProps) {
  const [open, setOpen] = useState<number | null>(null);
  const [active, setActive] = useState<number | null>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
  );

  const onDragStart = (e: DragStartEvent) => setActive(Number(e.active.id));
  const onDragEnd = (e: DragEndEvent) => {
    setActive(null);
    if (!e.over || e.active.id === e.over.id) return;
    const from = items.findIndex((q) => q.key === e.active.id);
    const to = items.findIndex((q) => q.key === e.over?.id);
    onChange(arrayMove(items, from, to));
  };
  const activeItem = items.find((q) => q.key === active);

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragStart={onDragStart} onDragEnd={onDragEnd} onDragCancel={() => setActive(null)}>
      <SortableContext items={items.map((q) => q.key)} strategy={verticalListSortingStrategy}>
        <ol className="q-list" aria-label="Core questions, in order">
          {items.map((q, i) => (
            <SortableQuestion
              key={q.key}
              q={q}
              num={i + 1}
              first={i === 0}
              last={i === items.length - 1}
              open={open === q.key}
              onlyOne={items.length === 1}
              onMove={(d) => onChange(arrayMove(items, i, i + d))}
              onToggle={() => setOpen(open === q.key ? null : q.key)}
              onRemove={() => onChange(items.filter((x) => x.key !== q.key))}
            />
          ))}
        </ol>
      </SortableContext>
      <DragOverlay dropAnimation={{ duration: 200, easing: "cubic-bezier(.2,.8,.2,1)" }}>
        {activeItem ? <QuestionCard q={activeItem} num={items.indexOf(activeItem) + 1} overlay /> : null}
      </DragOverlay>
    </DndContext>
  );
}
