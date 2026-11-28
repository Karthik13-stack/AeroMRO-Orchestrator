import { useEffect, useRef, type ReactNode } from "react";

export default function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      prev?.focus();
    };
  }, [onClose]);
  return (
    <div style={{ position: "fixed", inset: 0, background: "rgba(8,8,9,.78)", display: "grid", placeItems: "center", zIndex: 100, padding: 16 }}
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title} className="hud hud-pad" style={{ background: "var(--panel-solid)", maxWidth: 480, width: "100%" }}>
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  );
}
