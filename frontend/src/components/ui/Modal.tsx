import { ReactNode, useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Escape closes, Tab stays inside, focus goes back where it was. */
function useDialogFocus(ref: React.RefObject<HTMLElement | null>, onClose: () => void) {
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const el = ref.current;
    (el?.querySelector<HTMLElement>("[data-autofocus]") ?? el?.querySelector<HTMLElement>(FOCUSABLE))?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        closeRef.current();
      } else if (e.key === "Tab" && el) {
        const items = Array.from(el.querySelectorAll<HTMLElement>(FOCUSABLE));
        if (items.length === 0) return;
        const first = items[0];
        const last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      before?.focus?.();
    };
  }, [ref]);
}

interface ModalProps {
  title: ReactNode;
  children: ReactNode;
  actions?: ReactNode;
  icon?: ReactNode;
  onClose: () => void;
  /** alertdialog: a decision the person has to make. */
  role?: "dialog" | "alertdialog";
  /** Wraps the content in a form, so Enter submits. */
  onSubmit?: (e: React.FormEvent) => void;
}

export function Modal({ title, children, actions, icon, onClose, role = "dialog", onSubmit }: ModalProps) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const bodyId = useId();
  useDialogFocus(ref, onClose);
  const inner = (
    <>
      {icon && <div className="modal-icon">{icon}</div>}
      <h2 id={titleId} className="modal-title">{title}</h2>
      <div id={bodyId} className="modal-body">{children}</div>
      {actions && <div className="modal-actions">{actions}</div>}
    </>
  );
  return createPortal(
    <div className="backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} className="modal" role={role} aria-modal="true" aria-labelledby={titleId} aria-describedby={bodyId}>
        {onSubmit ? <form onSubmit={onSubmit}>{inner}</form> : inner}
      </div>
    </div>,
    document.body
  );
}

interface ConfirmProps {
  title: string;
  body: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  tone?: "danger" | "ink";
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** A yes/no question before something that can't be undone. */
export function ConfirmDialog({ title, body, confirmLabel, cancelLabel = "Cancel", tone = "danger", busy, onConfirm, onCancel }: ConfirmProps) {
  return (
    <Modal
      role="alertdialog"
      title={title}
      onClose={onCancel}
      actions={
        <>
          <button type="button" className="btn b-line" onClick={onCancel} data-autofocus>{cancelLabel}</button>
          <button type="button" className={`btn ${tone === "danger" ? "b-sig" : "b-ink"}`} onClick={onConfirm} disabled={busy}>
            {busy ? "Working…" : confirmLabel}
          </button>
        </>
      }
    >
      {body}
    </Modal>
  );
}

interface DrawerProps {
  title: ReactNode;
  eyebrow?: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  onClose: () => void;
}

/** A panel that slides in from the right. */
export function Drawer({ title, eyebrow, subtitle, children, onClose }: DrawerProps) {
  const ref = useRef<HTMLElement>(null);
  const titleId = useId();
  useDialogFocus(ref, onClose);
  return createPortal(
    <>
      <div className="backdrop soft" onMouseDown={onClose} aria-hidden="true" />
      <aside ref={ref} className="drawer" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="drawer-head">
          <div>
            {eyebrow && <div className="kicker" style={{ marginBottom: 10 }}>{eyebrow}</div>}
            <h2 id={titleId} className="h-card" style={{ fontSize: 24, lineHeight: 1.15 }}>{title}</h2>
            {subtitle && <div className="hint" style={{ marginTop: 4 }}>{subtitle}</div>}
          </div>
          <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <div className="drawer-body">{children}</div>
      </aside>
    </>,
    document.body
  );
}
