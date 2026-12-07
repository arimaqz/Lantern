import { cn } from "./ui";
import { useEffect, useRef, type ReactNode } from "react";
import { Icon } from "./visuals";
export function Dialog({
  title,
  children,
  onClose,
  className = "",
  error = "",
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  className?: string;
  error?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current;
    const opener = document.activeElement as HTMLElement;
    node?.showModal();
    return () => {
      node?.close();
      opener?.focus();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className={cn("modal " + className)}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        e.currentTarget.close();
        onClose();
      }}
    >
      <header className={cn("dialog-heading")}>
        <h2>{title}</h2>
        <button
          className={cn("icon-button")}
          onClick={onClose}
          aria-label={"Close " + title}
        >
          <Icon name="close" />
        </button>
      </header>
      {error && (
        <p role="alert" className={cn("failure")}>
          {error}
        </p>
      )}
      {children}
    </dialog>
  );
}
