import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { cn } from "./ui";

type Collection = { id: string; name: string; item_count: number };

export function SavedCollectionControl({
  value,
  onChange,
  onError,
}: {
  value: string;
  onChange: (id: string) => void;
  onError: (e: unknown) => void;
}) {
  const [collections, setCollections] = useState<Collection[]>([]);
  const [name, setName] = useState("");
  const [rename, setRename] = useState("");
  const [busy, setBusy] = useState(false);
  const [panel, setPanel] = useState(false);

  const reload = useCallback(async () => {
    setCollections(await api<Collection[]>("/collections"));
  }, []);

  useEffect(() => {
    void reload().catch(onError);
  }, [reload, onError]);

  const active = collections.find((c) => c.id === value);

  useEffect(() => {
    setRename(active?.name ?? "");
  }, [active?.id, active?.name]);

  return (
    <details
      className="relative text-sm"
      open={panel}
      onToggle={(e) => setPanel((e.target as HTMLDetailsElement).open)}
    >
      <summary className={cn("button secondary list-none cursor-pointer")}>
        Collection: {active ? active.name : "All saved"}
      </summary>
      <div className="absolute z-20 mt-1 min-w-[16rem] rounded-lg border border-line bg-panel p-3 shadow-lg">
        <label className="grid gap-1">
          <span className="text-xs text-muted">Filter by collection</span>
          <select
            value={value}
            onChange={(e) => onChange(e.target.value)}
            aria-label="Saved collection"
          >
            <option value="">All saved reports</option>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} · {c.item_count}
              </option>
            ))}
          </select>
        </label>
        <form
          className="mt-2 flex flex-wrap gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!name.trim()) return;
            setBusy(true);
            try {
              await api("/collections", {
                method: "POST",
                body: JSON.stringify({ name: name.trim() }),
              });
              setName("");
              await reload();
            } catch (err) {
              onError(err);
            } finally {
              setBusy(false);
            }
          }}
        >
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="New collection name"
            className="min-w-0 flex-1"
            aria-label="New collection name"
          />
          <button type="submit" className={cn("text-button")} disabled={busy}>
            Create
          </button>
        </form>
        {active && (
          <div className="mt-2 grid gap-2 border-t border-line pt-2">
            <input
              value={rename}
              onChange={(e) => setRename(e.target.value)}
              aria-label="Collection name"
            />
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className={cn("text-button")}
                onClick={async () => {
                  await api(`/collections/${active.id}`, {
                    method: "PATCH",
                    body: JSON.stringify({ name: rename.trim() }),
                  });
                  await reload();
                }}
              >
                Rename
              </button>
              <button
                type="button"
                className={cn("text-button failure")}
                onClick={async () => {
                  if (!confirm(`Delete collection “${active.name}”?`)) return;
                  await api(`/collections/${active.id}`, { method: "DELETE" });
                  onChange("");
                  await reload();
                }}
              >
                Delete
              </button>
              <a
                className={cn("text-button")}
                href={`/api/v1/collections/${active.id}/export`}
              >
                Export Markdown
              </a>
            </div>
          </div>
        )}
      </div>
    </details>
  );
}