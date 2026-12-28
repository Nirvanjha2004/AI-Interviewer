import { createContext, ReactNode, useCallback, useContext, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AlertCircle, Check } from "lucide-react";

interface Toast {
  id: number;
  text: string;
  tone: "good" | "bad";
  action?: { label: string; run: () => void };
}

type Show = (text: string, opts?: { tone?: Toast["tone"]; action?: Toast["action"] }) => void;

const ToastContext = createContext<Show | null>(null);

/** Short confirmations at the bottom of the screen ("Note saved"). */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(1);

  const show = useCallback<Show>((text, opts) => {
    const id = next.current++;
    setToasts((t) => [...t.slice(-2), { id, text, tone: opts?.tone ?? "good", action: opts?.action }]);
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4200);
  }, []);

  const value = useMemo(() => show, [show]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      {typeof document !== "undefined" &&
        createPortal(
          <div className="toast-stack" role="status" aria-live="polite">
            {toasts.map((t) => (
              <div key={t.id} className={`toast ${t.tone}`}>
                {t.tone === "bad" ? <AlertCircle size={16} aria-hidden="true" /> : <Check size={16} strokeWidth={2.6} aria-hidden="true" />}
                {t.text}
                {t.action && (
                  <button
                    type="button"
                    onClick={() => {
                      t.action?.run();
                      setToasts((all) => all.filter((x) => x.id !== t.id));
                    }}
                  >
                    {t.action.label}
                  </button>
                )}
              </div>
            ))}
          </div>,
          document.body
        )}
    </ToastContext.Provider>
  );
}

/** Falls back to doing nothing outside a provider (components rendered alone in tests). */
export function useToast(): Show {
  return useContext(ToastContext) ?? (() => undefined);
}
