import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AlertCircle, CheckCircle2, LoaderCircle, X, type LucideIcon } from "lucide-react";

type ModalProps = {
  title: string;
  icon?: LucideIcon;
  heading?: ReactNode;
  children: ReactNode;
  actions?: ReactNode;
  onClose: () => void;
  busy?: boolean;
  wide?: boolean;
  className?: string;
};

// Native modal stacking keeps the editor (including scroll and selection) mounted.
export function Modal({
  title,
  icon: Icon,
  heading,
  children,
  actions,
  onClose,
  busy,
  wide,
  className = "",
}: ModalProps) {
  const modal = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = modal.current!;
    dialog.showModal();
    dialog.querySelector<HTMLElement>("[data-initial-focus]")?.focus({ preventScroll: true });
    return () => dialog.close();
  }, []);
  return createPortal(
    <dialog
      ref={modal}
      className={`st-modal ${wide ? "st-wide" : ""} ${className}`}
      aria-label={title}
      aria-busy={busy}
      onCancel={(e) => {
        e.preventDefault();
        e.stopPropagation();
        if (!busy) onClose();
      }}
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => e.stopPropagation()}
    >
      <header className="st-heading" inert={!!busy}>
        {heading ?? (
          <h2>
            {Icon && (
              <span className="st-mark">
                <Icon size={21} />
              </span>
            )}
            {title}
          </h2>
        )}
        <button
          type="button"
          className="st-icon st-close"
          aria-label={"关闭" + title}
          title="关闭"
          disabled={busy}
          onClick={onClose}
        >
          <X size={20} />
        </button>
      </header>
      {children}
      {actions && <footer className="st-footer">{actions}</footer>}
    </dialog>,
    document.body,
  );
}

export function Decision({
  title,
  children,
  confirm,
  destructive,
  onAccept,
  onClose,
  busy,
  extra,
}: {
  title: string;
  children: ReactNode;
  confirm: string;
  destructive?: boolean;
  onAccept: () => void;
  onClose: () => void;
  busy?: boolean;
  extra?: ReactNode;
}) {
  return (
    <Modal
      title={title}
      onClose={onClose}
      busy={busy}
      actions={
        <>
          <button type="button" disabled={busy} onClick={onClose} data-initial-focus>
            取消
          </button>
          {extra}
          <button
            type="button"
            className={destructive ? "st-danger-fill" : "st-primary"}
            disabled={busy}
            onClick={onAccept}
          >
            {busy && <Spinner />}
            {confirm}
          </button>
        </>
      }
    >
      <div className="st-body st-stack">{children}</div>
    </Modal>
  );
}

export function Spinner() {
  return <LoaderCircle size={16} className="st-spin" aria-label="正在处理" />;
}

export function Notice({ children, ok = false }: { children?: ReactNode; ok?: boolean }) {
  if (!children) return null;
  const Icon = ok ? CheckCircle2 : AlertCircle;
  return (
    <div role={ok ? "status" : "alert"} className={ok ? "st-success" : "st-error"}>
      <Icon size={16} />
      <span>{children}</span>
    </div>
  );
}

export function useStatus() {
  const [status, report] = useState("");
  useEffect(() => {
    if (!status) return;
    const timer = window.setTimeout(() => report(""), 4000);
    return () => window.clearTimeout(timer);
  }, [status]);
  return [status, report] as const;
}

export function useAction() {
  const active = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run(operation: () => Promise<void>) {
    if (active.current) return;
    active.current = true;
    setBusy(true);
    setError("");
    try {
      await operation();
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error));
    } finally {
      active.current = false;
      setBusy(false);
    }
  }
  return { run, busy, error, setError };
}

export function joinPath(base: string, ...parts: string[]) {
  return [base.trim().replace(/\/+$/, ""), ...parts].join("/");
}

export function sizeLabel(bytes: number) {
  if (bytes >= 1073741824) return (bytes / 1073741824).toFixed(1) + " GB";
  if (bytes >= 1048576) return (bytes / 1048576).toFixed(1) + " MB";
  if (bytes >= 1024) return (bytes / 1024).toFixed(1) + " KB";
  return bytes + " B";
}
