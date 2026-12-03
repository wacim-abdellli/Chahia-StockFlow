import { useEffect, useState, type ReactNode } from "react";

interface ConfirmModalProps {
  open: boolean;
  title: string;
  description: ReactNode;
  confirmLabel: string;
  confirmVariant?: "primary" | "danger";
  inputLabel?: string;
  inputDefault?: string;
  inputPlaceholder?: string;
  inputRequired?: boolean;
  busy?: boolean;
  onCancel: () => void;
  onConfirm: (inputValue: string) => void;
}

export function ConfirmModal({
  open,
  title,
  description,
  confirmLabel,
  confirmVariant = "primary",
  inputLabel,
  inputDefault = "",
  inputPlaceholder,
  inputRequired = false,
  busy = false,
  onCancel,
  onConfirm,
}: ConfirmModalProps) {
  const [val, setVal] = useState(inputDefault);

  useEffect(() => {
    if (open) {
      setVal(inputDefault);
    }
  }, [open, inputDefault]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy, onCancel]);

  if (!open) return null;

  const canSubmit = !inputRequired || val.trim().length > 0;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="modal-title">
      <div className="modal-card">
        <h3 id="modal-title" style={{ marginTop: 0, marginBottom: 8 }}>
          {title}
        </h3>
        <div style={{ color: "var(--muted)", fontSize: "0.92rem", marginBottom: 14 }}>
          {description}
        </div>
        {inputLabel && (
          <div className="field">
            <label htmlFor="modal-input">{inputLabel}</label>
            <input
              id="modal-input"
              value={val}
              placeholder={inputPlaceholder}
              onChange={(e) => setVal(e.target.value)}
              autoFocus
            />
          </div>
        )}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 16 }}>
          <button className="btn" type="button" disabled={busy} onClick={onCancel}>
            Annuler
          </button>
          <button
            className={`btn ${confirmVariant === "danger" ? "btn-danger" : "btn-primary"}`}
            type="button"
            disabled={busy || !canSubmit}
            onClick={() => onConfirm(val.trim())}
          >
            {busy ? "Traitement…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
