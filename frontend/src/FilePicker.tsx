import { useEffect, useRef, useState } from "react";
import { cn } from "./ui";

export function FilePicker({
  id,
  accept,
  disabled,
  onChosen,
}: {
  id: string;
  accept: string;
  disabled?: boolean;
  onChosen: (file: File) => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [chosen, setChosen] = useState("No file chosen");
  useEffect(() => {
    setChosen("No file chosen");
    if (inputRef.current) inputRef.current.value = "";
  }, []);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <input
        ref={inputRef}
        id={id}
        type="file"
        accept={accept}
        disabled={disabled}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (!file) return;
          setChosen(file.name);
          onChosen(file);
        }}
      />
      <button
        type="button"
        className={cn("button secondary")}
        disabled={disabled}
        onClick={() => inputRef.current?.click()}
      >
        Choose file
      </button>
      <span className="min-w-0 truncate text-sm text-muted">{chosen}</span>
    </div>
  );
}