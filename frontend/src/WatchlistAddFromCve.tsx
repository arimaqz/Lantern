import { useEffect, useState } from "react";
import { api } from "./api";
import { cn } from "./ui";
import { Dialog } from "./Dialog";

type Watchlist = {
  id: string;
  name: string;
  enabled: boolean;
  rule_count: number;
};

type Rule = { id: string; rule_type: string; value: string; enabled: boolean };

export function WatchlistAddFromCve({
  cveId,
  onError,
}: {
  cveId: string;
  onError?: (e: unknown) => void;
}) {
  const [open, setOpen] = useState(false);
  const [lists, setLists] = useState<Watchlist[]>([]);
  const [rules, setRules] = useState<Record<string, Rule[]>>({});
  const [choice, setChoice] = useState("");
  const [newName, setNewName] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");

  useEffect(() => {
    if (!open) return;
    void api<Watchlist[]>("/watchlists")
      .then(async (rows) => {
        setLists(rows);
        const map: Record<string, Rule[]> = {};
        await Promise.all(
          rows.map(async (list) => {
            map[list.id] = await api<Rule[]>(`/watchlists/${list.id}/rules`);
          }),
        );
        setRules(map);
        if (rows.length === 1) setChoice(rows[0].id);
      })
      .catch((e) => onError?.(e));
  }, [open, onError]);

  const alreadyOn = (listId: string) =>
    (rules[listId] ?? []).some(
      (rule) => rule.rule_type === "cve_id" && rule.value.toUpperCase() === cveId.toUpperCase(),
    );

  async function addToList(listId: string) {
    setBusy(true);
    setStatus("");
    try {
      if (alreadyOn(listId)) {
        setStatus("This CVE is already on that watchlist.");
        return;
      }
      await api(`/watchlists/${listId}/rules`, {
        method: "POST",
        body: JSON.stringify({ rule_type: "cve_id", value: cveId }),
      });
      setStatus("Added to watchlist.");
      setOpen(false);
    } catch (e) {
      onError?.(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className={cn("button secondary")}
        onClick={() => {
          setStatus("");
          setOpen(true);
        }}
      >
        Add to watchlist
      </button>
      {status && !open && (
        <p role="status" className="text-sm text-muted">
          {status}
        </p>
      )}
      {open && (
        <Dialog title="Add to watchlist" onClose={() => setOpen(false)}>
          <p className="text-sm text-muted">
            Add <span className="font-mono">{cveId}</span> as a CVE rule on a watchlist.
          </p>
          {lists.length === 0 ? (
            <label className="grid gap-1 text-sm">
              <span>New watchlist name</span>
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Watchlist name"
              />
            </label>
          ) : (
            <label className="grid gap-1 text-sm">
              <span>Watchlist</span>
              <select value={choice} onChange={(e) => setChoice(e.target.value)}>
                <option value="">Choose…</option>
                {lists.map((list) => (
                  <option key={list.id} value={list.id}>
                    {list.name}
                    {alreadyOn(list.id) ? " · already listed" : ""}
                  </option>
                ))}
              </select>
            </label>
          )}
          {lists.length > 0 && (
            <label className="mt-2 grid gap-1 text-sm">
              <span>Or create a watchlist</span>
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="New watchlist name"
              />
            </label>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              className={cn("button")}
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  let listId = choice;
                  if (newName.trim()) {
                    const created = await api<Watchlist>("/watchlists", {
                      method: "POST",
                      body: JSON.stringify({ name: newName.trim() }),
                    });
                    listId = created.id;
                  }
                  if (!listId) {
                    setStatus("Choose or create a watchlist.");
                    return;
                  }
                  await addToList(listId);
                } catch (e) {
                  onError?.(e);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Add CVE rule
            </button>
            <button
              type="button"
              className={cn("button secondary")}
              onClick={() => setOpen(false)}
            >
              Cancel
            </button>
          </div>
          {status && (
            <p role="status" className="text-sm text-muted">
              {status}
            </p>
          )}
        </Dialog>
      )}
    </>
  );
}