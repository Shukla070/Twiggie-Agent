import { useEffect, useRef, type ReactNode } from "react";

/** The browser's own dialog: it keeps the focus inside and closes with Escape. */
export function Dialog(props: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={props.title}
      onCancel={props.onClose}
      onClick={(event) => event.target === ref.current && props.onClose()}
      className="bg-counter text-ink m-auto w-[min(36rem,calc(100vw-2rem))] rounded-lg"
    >
      <div className="grid gap-5 p-6">
        <div className="flex items-start justify-between gap-4">
          <h2 className="text-2xl font-bold">{props.title}</h2>
          <button className="btn-quiet" onClick={props.onClose}>
            Close
          </button>
        </div>
        {props.children}
      </div>
    </dialog>
  );
}
