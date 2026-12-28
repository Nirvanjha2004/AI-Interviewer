import { useState } from "react";
import { AuthSession } from "../lib/auth";
import { PasswordAuthForm, PasswordMode } from "./PasswordAuthForm";
import { Modal } from "./ui/Modal";

interface AuthDialogProps {
  apiBaseUrl: string;
  initialMode?: PasswordMode;
  onClose: () => void;
  onAuthed: (session: AuthSession) => void;
}

/** Password login in a dialog, opened from anywhere with openAuth(). */
export function AuthDialog({ apiBaseUrl, initialMode = "signup", onClose, onAuthed }: AuthDialogProps) {
  const [mode, setMode] = useState<PasswordMode>(initialMode);
  return (
    <Modal title={mode === "signup" ? "Create your account" : "Welcome back"} onClose={onClose}>
      <p style={{ marginBottom: 22 }}>
        {mode === "signup"
          ? "An account keeps your coaching notebook, so every interview builds on the last one."
          : "Log in to pick up where your notebook left off."}
      </p>
      <PasswordAuthForm apiBaseUrl={apiBaseUrl} mode={mode} onModeChange={setMode} onAuthed={onAuthed} />
    </Modal>
  );
}
