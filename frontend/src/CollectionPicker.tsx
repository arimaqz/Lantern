import { useEffect, useState } from "react";
import { api } from "./api";
import { cn } from "./ui";

type Collection = { id: string; name: string; item_count: number };

export function CollectionPicker({
  itemId,
  cveId,
  onError,
}: {
  itemId?: string;
  cveId?: string;
  onError?: (e: unknown) => void;
}) {
  const [collections, setCollections] = useState<Collection[]>([]);
  const [selected, setSelected] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState("");

  useEffect(() => {
    void api<Collection[]>("/collections")
      .then(setCollections)
      .catch((e) => onError?.(e));
  }, [onError]);

  if (!itemId && !cveId) return null;

  return (
    <div className="mt-3 border-t border-line pt-3 text-sm">
      <label className="grid gap-1">
        <span>Add to collection</span>
        <select
          value={selected}
          onChange={(e) => setSelected(e.target.value)}
          aria-label="Collection"
        >
          <option value="">Choose collection…</option>
          {collections.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      <input
        className="mt-2 w-full"
        placeholder="Optional note"
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <button
        type="button"
        className={cn("button secondary mt-2")}
        disabled={!selected || busy}
        onClick={async () => {
          setBusy(true);
          setDone("");
          try {
            await api(`/collections/${selected}/items`, {
              method: "POST",
              body: JSON.stringify({
                item_id: itemId,
                cve_id: cveId,
                note: note.trim(),
              }),
            });
            setDone("Added to collection.");
            setNote("");
          } catch (e) {
            onError?.(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        Add
      </button>
      {done && <p role="status" className="text-muted">{done}</p>}
    </div>
  );
}