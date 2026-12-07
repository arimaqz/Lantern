import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { cn } from "./ui";
import { Bidi } from "./visuals";

type Collection = { id: string; name: string; item_count: number };
type Member = {
  id: string;
  item_id: string | null;
  cve_id: string | null;
  note: string;
  title?: string;
  unavailable?: boolean;
};

export function SavedCollections({
  onOpenItem,
  onOpenCve,
}: {
  onOpenItem: (id: string) => void;
  onOpenCve: (id: string) => void;
}) {
  const [collections, setCollections] = useState<Collection[]>([]);
  const [active, setActive] = useState<string | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [name, setName] = useState("");
  const [rename, setRename] = useState("");
  const [busy, setBusy] = useState(false);

  const reload = useCallback(async () => {
    setCollections(await api<Collection[]>("/collections"));
  }, []);

  const reloadMembers = useCallback(async (collectionId: string) => {
    setMembers(await api<Member[]>(`/collections/${collectionId}/items`));
  }, []);

  useEffect(() => {
    void reload().catch(() => setCollections([]));
  }, [reload]);

  useEffect(() => {
    if (!active) {
      setMembers([]);
      return;
    }
    void reloadMembers(active).catch(() => setMembers([]));
  }, [active, reloadMembers]);

  return (
    <section className={cn("surface mb-4")} aria-label="Collections">
      <h2 className="text-base font-semibold">Collections</h2>
      <p className="text-sm text-muted">
        Named lists with optional notes. Saving a report is independent of
        collection membership.
      </p>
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
          } finally {
            setBusy(false);
          }
        }}
      >
        <label className="sr-only" htmlFor="new-collection-name">
          New collection name
        </label>
        <input
          id="new-collection-name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Collection name"
          className="min-w-[12rem] flex-1"
        />
        <button type="submit" className={cn("button secondary")} disabled={busy}>
          Create
        </button>
      </form>
      <ul className="mt-3 grid gap-2 text-sm">
        {collections.map((col) => (
          <li key={col.id}>
            <button
              type="button"
              className={cn("text-button w-full text-left")}
              onClick={() => {
                setActive(active === col.id ? null : col.id);
                setRename(col.name);
              }}
            >
              <strong>{col.name}</strong> · {col.item_count} items
            </button>
            {active === col.id && (
              <div className="ms-2 mt-1 border-s border-line ps-3">
                <div className="flex flex-wrap gap-2">
                  <input
                    value={rename}
                    onChange={(e) => setRename(e.target.value)}
                    aria-label="Collection name"
                  />
                  <button
                    type="button"
                    className={cn("text-button")}
                    onClick={async () => {
                      await api(`/collections/${col.id}`, {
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
                      await api(`/collections/${col.id}`, { method: "DELETE" });
                      setActive(null);
                      await reload();
                    }}
                  >
                    Delete collection
                  </button>
                  <a
                    className={cn("text-button")}
                    href={`/api/v1/collections/${col.id}/export`}
                  >
                    Export Markdown
                  </a>
                </div>
                <ul className="mt-2 grid gap-1">
                  {members.map((m) => (
                    <MemberRow
                      key={m.id}
                      colId={col.id}
                      member={m}
                      onOpenItem={onOpenItem}
                      onOpenCve={onOpenCve}
                      onChanged={() => reloadMembers(col.id)}
                    />
                  ))}
                </ul>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function MemberRow({
  colId,
  member,
  onOpenItem,
  onOpenCve,
  onChanged,
}: {
  colId: string;
  member: Member;
  onOpenItem: (id: string) => void;
  onOpenCve: (id: string) => void;
  onChanged: () => void;
}) {
  const [note, setNote] = useState(member.note || "");
  return (
    <li className="flex flex-wrap items-center gap-2">
      {member.unavailable ? (
        <span className="text-muted">Unavailable item</span>
      ) : member.cve_id ? (
        <button
          type="button"
          className="font-mono text-accent"
          onClick={() => onOpenCve(member.cve_id!)}
        >
          {member.cve_id}
        </button>
      ) : member.item_id ? (
        <button type="button" className="text-accent" onClick={() => onOpenItem(member.item_id!)}>
          <Bidi text={member.title || "Report"} />
        </button>
      ) : null}
      <input
        className="min-w-[8rem] flex-1"
        value={note}
        onChange={(e) => setNote(e.target.value)}
        aria-label="Collection note"
      />
      <button
        type="button"
        className={cn("text-button")}
        onClick={async () => {
          await api(`/collections/${colId}/items/${member.id}`, {
            method: "PATCH",
            body: JSON.stringify({ note }),
          });
          onChanged();
        }}
      >
        Save note
      </button>
      <button
        type="button"
        className={cn("text-button failure")}
        onClick={async () => {
          await api(`/collections/${colId}/items/${member.id}`, {
            method: "DELETE",
          });
          onChanged();
        }}
      >
        Remove
      </button>
    </li>
  );
}