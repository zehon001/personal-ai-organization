import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";

export type Confirmation = {
  title: string;
  detail: string;
  label: string;
};

const Context = createContext<(request: Confirmation) => Promise<boolean>>(
  async () => false,
);

export function useConfirmation() {
  return useContext(Context);
}

export function ConfirmationProvider({ children }: { children: ReactNode }) {
  const box = useRef<HTMLDialogElement>(null);
  const title = useId();
  const detail = useId();
  const resolve = useRef<(allowed: boolean) => void>(null);
  const [request, setRequest] = useState<Confirmation>();

  const ask = useCallback((next: Confirmation) => {
    if (resolve.current) return Promise.resolve(false);
    return new Promise<boolean>((complete) => {
      resolve.current = complete;
      setRequest(next);
    });
  }, []);

  const finish = useCallback((allowed: boolean) => {
    const complete = resolve.current;
    resolve.current = null;
    box.current?.close();
    setRequest(undefined);
    complete?.(allowed);
  }, []);

  useEffect(() => {
    if (request && !box.current?.open) box.current?.showModal();
  }, [request]);

  useEffect(() => {
    const cancel = () => {
      if (resolve.current) finish(false);
    };
    window.addEventListener("hashchange", cancel);
    return () => window.removeEventListener("hashchange", cancel);
  }, [finish]);

  return (
    <Context.Provider value={ask}>
      {children}
      <dialog
        className="action-dialog"
        ref={box}
        aria-labelledby={title}
        aria-describedby={detail}
        onCancel={(event) => {
          event.preventDefault();
          finish(false);
        }}
      >
        {request && (
          <>
            <h2 id={title}>{request.title}</h2>
            <p id={detail}>{request.detail}</p>
            <footer>
              <button
                type="button"
                className="button"
                onClick={() => finish(false)}
                autoFocus
              >
                取消
              </button>
              <button
                type="button"
                className="button danger"
                onClick={() => finish(true)}
              >
                {request.label}
              </button>
            </footer>
          </>
        )}
      </dialog>
    </Context.Provider>
  );
}
