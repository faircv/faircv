import { ReactNode, useEffect, useRef } from "react";

// Popup centrato, usato in tutto il sito al posto di alert() e confirm().
// Senza onClose non si puo' chiudere (es. mentre si invia la candidatura).
export default function Modal({ title, icon, children, footer, onClose }: {
  title: string; icon?: string; children: ReactNode; footer?: ReactNode; onClose?: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    if (!el.open) el.showModal();
    return () => el.close();
  }, []);

  return (
    <dialog ref={ref} className="modal" aria-label={title}
      onCancel={(e) => { e.preventDefault(); onClose?.(); }}
      onMouseDown={(e) => { if (e.target === ref.current) onClose?.(); }}>
      <div className="modal-box">
        <header>
          {icon && <span className="modal-icon" aria-hidden>{icon}</span>}
          <h3>{title}</h3>
          {onClose && <button type="button" className="icon-btn" aria-label="Chiudi" onClick={onClose}>✕</button>}
        </header>
        <div className="modal-body">{children}</div>
        {footer && <footer>{footer}</footer>}
      </div>
    </dialog>
  );
}
