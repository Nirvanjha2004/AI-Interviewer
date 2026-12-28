import { DragEvent, useRef, useState } from "react";
import { Check, Upload, X } from "lucide-react";

export type ResumeMode = "upload" | "paste";

interface Props {
  mode: ResumeMode;
  onMode: (mode: ResumeMode) => void;
  file: File | null;
  onFile: (file: File | null) => void;
  text: string;
  onText: (text: string) => void;
  invalid: boolean;
  disabled?: boolean;
}

const ACCEPT = [".pdf", ".txt", ".md"];
const MAX_BYTES = 5 * 1024 * 1024;

function formatSize(bytes: number): string {
  return bytes > 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} KB`;
}

/** Resume as a dropped or picked file, or pasted text. */
export function ResumeInput({ mode, onMode, file, onFile, text, onText, invalid, disabled }: Props) {
  const [over, setOver] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const take = (f: File | undefined | null) => {
    setOver(false);
    if (!f) return;
    const ext = `.${f.name.split(".").pop()?.toLowerCase()}`;
    if (!ACCEPT.includes(ext)) return setFileError("That file type isn't supported. Use a PDF, TXT or Markdown file.");
    if (f.size > MAX_BYTES) return setFileError("The resume file must be under 5 MB.");
    setFileError(null);
    onFile(f);
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    if (!disabled) take(e.dataTransfer.files?.[0]);
  };
  const onDragOver = (e: DragEvent) => {
    e.preventDefault();
    if (!disabled && !over) setOver(true);
  };

  return (
    <section aria-labelledby="resume-h" className="panel prep-panel">
      <div className="prep-panel-head">
        <h2 id="resume-h" className="h-card">Your resume</h2>
        <div className="seg" role="tablist" aria-label="Resume input">
          <button type="button" role="tab" aria-selected={mode === "upload"} onClick={() => onMode("upload")}>Upload</button>
          <button type="button" role="tab" aria-selected={mode === "paste"} onClick={() => onMode("paste")}>Paste text</button>
        </div>
      </div>

      {mode === "upload" && !file && (
        <label
          className={`dropzone resume-drop ${over ? "over" : ""}`}
          onDragOver={onDragOver}
          onDragEnter={onDragOver}
          onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setOver(false)}
          onDrop={onDrop}
        >
          <span className="drop-icon"><Upload size={22} strokeWidth={1.8} aria-hidden="true" /></span>
          <span style={{ fontWeight: 600, fontSize: 15 }}>{over ? "Drop it here" : "Drag your resume here"}</span>
          <span className="hint">or click to browse · PDF, TXT or Markdown, up to 5 MB</span>
          <input ref={input} className="sr-only" type="file" accept={ACCEPT.join(",")} disabled={disabled} aria-label="Resume file" onChange={(e) => take(e.target.files?.[0])} />
        </label>
      )}

      {mode === "upload" && file && (
        <div className="file-chip pop-in">
          <span className="file-ext">{(file.name.split(".").pop() || "doc").toUpperCase().slice(0, 4)}</span>
          <span style={{ flex: 1, minWidth: 0 }}>
            <span className="file-name">{file.name}</span>
            <span className="hint" style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 4 }}>
              <Check size={14} strokeWidth={2.4} color="var(--good)" aria-hidden="true" />{formatSize(file.size)} · ready
            </span>
          </span>
          <button type="button" className="icon-btn" aria-label="Remove file" onClick={() => onFile(null)} disabled={disabled}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
      )}

      {mode === "paste" && (
        <>
          <label className="label" htmlFor="resume-text">Resume text</label>
          <textarea
            id="resume-text"
            className="field scroll"
            rows={9}
            placeholder="Paste your resume. Experience bullets matter most."
            value={text}
            onChange={(e) => onText(e.target.value)}
            aria-invalid={invalid}
            disabled={disabled}
          />
        </>
      )}

      {fileError && <p role="alert" className="field-error">{fileError}</p>}
      {invalid && !fileError && <p role="alert" className="field-error">Add a resume file or paste its text.</p>}
    </section>
  );
}
