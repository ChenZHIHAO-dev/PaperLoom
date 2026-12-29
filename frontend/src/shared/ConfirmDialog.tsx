import { useCallback, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, FilePenLine } from "lucide-react";
import { Dialog } from "./Dialog";
import { usePreferences } from "../features/settings/preferences";
import "./confirm.css";

export interface ConfirmOptions {
  title: string;
  description: ReactNode;
  confirmLabel: string;
  onConfirm: () => void;
  danger?: boolean;
  cancelLabel?: string;
  alternative?: { label: string; action: () => void; danger?: boolean };
}

export function ConfirmDialog({
  title,
  description,
  confirmLabel,
  onConfirm,
  onClose,
  danger,
  cancelLabel,
  alternative,
}: ConfirmOptions & { onClose: () => void }) {
  const { tr } = usePreferences();
  const callback = useRef(onClose);
  callback.current = onClose;
  const close = useCallback(() => callback.current(), []);
  return createPortal(
    <Dialog label={title} className="pl-confirm" onClose={close}>
      <div className="confirm-heading">
        {danger ? <AlertTriangle size={22} /> : <FilePenLine size={22} />}
        <h2>{title}</h2>
      </div>
      <div className="confirm-text">{description}</div>
      <div className="confirm-actions">
        <button type="button" className="button secondary" onClick={close}>
          {cancelLabel || tr("取消", "Cancel")}
        </button>
        {alternative && (
          <button
            type="button"
            className={
              alternative.danger ? "button confirm-discard" : "button secondary"
            }
            onClick={alternative.action}
          >
            {alternative.label}
          </button>
        )}
        <button
          type="button"
          className={danger ? "button confirm-danger" : "button primary"}
          onClick={onConfirm}
        >
          {confirmLabel}
        </button>
      </div>
    </Dialog>,
    document.body,
  );
}
