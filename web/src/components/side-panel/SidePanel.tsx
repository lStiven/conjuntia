import { useEffect, useId, useRef, type ReactNode } from "react";
import "./side-panel.css";

export interface SidePanelProps {
  readonly title: string;
  /** Closes the panel: the close button, the scrim and Escape all call it. */
  readonly onClose: () => void;
  readonly closeLabel: string;
  readonly children: ReactNode;
  /** The buttons at the bottom (cancel and the main action); none when choosing closes it. */
  readonly footer?: ReactNode;
  /** Always a bottom sheet, whatever the width (the phone menu's "Más"). */
  readonly sheet?: boolean;
  /** On a phone, as tall as the screen: for what is searched with the keyboard open. */
  readonly full?: boolean;
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * A floating card for a form (design roadmap 2.5): a side panel that slides in on a desktop and
 * a bottom sheet on a phone. It is a modal dialog: the focus goes in and stays in, Escape closes
 * it and the focus goes back to what opened it. The content may change while it is open (one
 * panel leading to another) without losing the place to return to.
 */
export function SidePanel({
  title,
  onClose,
  closeLabel,
  children,
  footer,
  sheet = false,
  full = false,
}: SidePanelProps) {
  const root = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });

  useEffect(() => {
    const opener = document.activeElement;
    root.current?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        close.current();
        return;
      }
      if (event.key !== "Tab" || root.current === null) {
        return;
      }
      const inside = Array.from(root.current.querySelectorAll<HTMLElement>(FOCUSABLE));
      const first = inside[0];
      const last = inside[inside.length - 1];
      if (first === undefined || last === undefined) {
        return;
      }
      const here = document.activeElement;
      if (!root.current.contains(here)) {
        event.preventDefault();
        first.focus();
      } else if (event.shiftKey && here === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && here === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      if (opener instanceof HTMLElement && opener.isConnected) {
        opener.focus();
      }
    };
  }, []);

  return (
    <>
      <button
        type="button"
        className="side-scrim"
        tabIndex={-1}
        aria-label={closeLabel}
        onClick={onClose}
      />
      <dialog
        ref={root}
        open
        className={`side-panel${sheet ? " sheet" : ""}${full ? " full" : ""}`}
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <span className="side-grab" aria-hidden="true" />
        <div className="side-head">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="side-close" aria-label={closeLabel} onClick={onClose}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M18 6L6 18M6 6l12 12" />
            </svg>
          </button>
        </div>
        <div className="side-body">{children}</div>
        {footer !== undefined && <div className="side-foot">{footer}</div>}
      </dialog>
    </>
  );
}
