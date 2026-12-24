import { useEffect, useRef, type RefObject } from "react";

/**
 * Closes a floating list, not a modal one, when the person leaves it: a press or the focus
 * outside `root`, or Escape, which takes the focus back to the button that opened it.
 */
export function useDismiss(
  open: boolean,
  root: RefObject<HTMLElement | null>,
  opener: RefObject<HTMLElement | null>,
  onDismiss: () => void,
): void {
  const dismiss = useRef(onDismiss);
  useEffect(() => {
    dismiss.current = onDismiss;
  });

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const outside = (event: Event) => {
      if (event.target instanceof Node && root.current?.contains(event.target) === false) {
        dismiss.current();
      }
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        dismiss.current();
        opener.current?.focus();
      }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open, root, opener]);
}
