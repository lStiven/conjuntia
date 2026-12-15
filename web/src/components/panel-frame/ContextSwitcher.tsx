import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Skeleton } from "../skeleton/Skeleton";
import "./context-switcher.css";

export interface ContextOption {
  readonly id: string;
  readonly name: string;
  readonly initials: string;
  readonly current: boolean;
}

export interface ContextSwitcherProps {
  /** Where the person is: the community's (or the platform's) name. */
  readonly name: string;
  readonly initials: string;
  /** The role they enter with, in words ("Administración del conjunto"). */
  readonly role: string;
  /** The places they can go to. With nowhere else to go the name is plain text, not a control. */
  readonly options: readonly ContextOption[];
  /** The accessible name of the list ("Cambiar de conjunto"). */
  readonly label: string;
  /** How an option becomes a link; the shell owns the routes. */
  readonly renderOption: (option: ContextOption, className: string) => ReactNode;
  /** Extra links after the options (back to the platform panel). */
  readonly footer?: ReactNode;
}

/**
 * The header's place while the community or the account loads (design roadmap 2.6): the same
 * chip and role line, in grey, so the screen under it does not move when the name arrives.
 */
export function ContextSkeleton() {
  return (
    <div className="context-who" aria-hidden="true">
      <div className="context-chip plain">
        <span className="dot skeleton" />
        <Skeleton className="skeleton-line name" width="9rem" />
      </div>
      <p className="context-role">
        <Skeleton className="skeleton-line" width="12rem" />
      </p>
    </div>
  );
}

/**
 * Where you are and who you are, in one place (design roadmap 2.7): the name of the community
 * with an arrow that opens the list to change it, and under it the role you enter with. When
 * there is nowhere else to go the name is not a control, so nothing looks like a button and is
 * not one.
 */
export function ContextSwitcher({
  name,
  initials,
  role,
  options,
  label,
  renderOption,
  footer,
}: ContextSwitcherProps) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const listId = useId();
  const switchable = options.some((option) => !option.current) || footer !== undefined;

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const outside = (event: PointerEvent) => {
      if (
        root.current !== null &&
        event.target instanceof Node &&
        !root.current.contains(event.target)
      ) {
        setOpen(false);
      }
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    };
    // Choosing a place (a link inside the list) closes it.
    const chosen = (event: MouseEvent) => {
      if (event.target instanceof Element && event.target.closest(".context-pop a") !== null) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    document.addEventListener("click", chosen);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
      document.removeEventListener("click", chosen);
    };
  }, [open]);

  const chip = (
    <>
      <span className="dot" aria-hidden="true">
        {initials}
      </span>
      <span className="name">{name}</span>
    </>
  );

  return (
    <div className="context-who" ref={root}>
      {switchable ? (
        <button
          ref={button}
          type="button"
          className="context-chip context-switch"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => {
            setOpen(!open);
          }}
        >
          {chip}
          <svg viewBox="0 0 24 24" aria-hidden="true" className="chev">
            <path d="M6 9l6 6 6-6" />
          </svg>
        </button>
      ) : (
        <div className="context-chip plain">{chip}</div>
      )}
      <p className="context-role">
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 3l8 3v6c0 4.5-3.2 8-8 9-4.8-1-8-4.5-8-9V6z" />
        </svg>
        {role}
      </p>
      {switchable && open && (
        <ul id={listId} className="context-pop" aria-label={label}>
          {options.map((option) => (
            <li key={option.id}>
              {renderOption(option, `context-option${option.current ? " current" : ""}`)}
            </li>
          ))}
          {footer !== undefined && <li className="context-foot">{footer}</li>}
        </ul>
      )}
    </div>
  );
}
