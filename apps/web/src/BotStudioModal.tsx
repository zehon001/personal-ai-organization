import { lazy, Suspense, useEffect, useRef } from "react";
import { X } from "lucide-react";
import { State } from "./ui";
import "./bot-studio.css";

const BotStudio = lazy(() => import("./BotStudio"));

export default function BotStudioModal({
  id,
  query,
  onClose,
}: {
  id: string;
  query: URLSearchParams;
  onClose: (published: boolean) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const guard = useRef<(() => boolean) | null>(null);
  const published = useRef(false);
  useEffect(() => {
    const modal = dialog.current;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    modal?.showModal();
    return () => {
      modal?.close();
      document.body.style.overflow = overflow;
    };
  }, []);
  function close() {
    if (!guard.current || guard.current()) dialog.current?.close();
  }
  return (
    <dialog
      ref={dialog}
      className="bot-studio-modal"
      aria-label="Bot 编辑"
      onCancel={(event) => {
        if (event.target !== event.currentTarget) return;
        event.preventDefault();
        close();
      }}
      onClose={(event) => {
        if (event.target === event.currentTarget) onClose(published.current);
      }}
    >
      <button
        type="button"
        className="icon-button bot-studio-close"
        aria-label="关闭 Bot 编辑"
        onClick={close}
        autoFocus
      >
        <X size={20} />
      </button>
      <Suspense fallback={<State kind="loading" />}>
        <BotStudio
          id={id}
          query={query}
          guard={guard}
          onPublished={() => {
            published.current = true;
          }}
        />
      </Suspense>
    </dialog>
  );
}
