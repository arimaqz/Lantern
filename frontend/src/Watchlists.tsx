import { type ReactNode, useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { cn } from "./ui";
import { Bidi, Icon } from "./visuals";

type Watchlist = {
  id: string;
  name: string;
  enabled: boolean;
  rule_count: number;
};

type InboxItem = {
  id: string;
  cve_id: string | null;
  item_id: string | null;
  catalog_available?: boolean;
  title: string;
  match_reasons: { reason: string }[];
  read_at: string | null;
  created_at: string;
};

export function Watchlists({
  onOpenCve,
  onOpenReport,
  onError,
  initialCveRule = "",
}: {
  onOpenCve: (cveId: string) => void;
  onOpenReport: (itemId: string) => void;
  onError?: (e: unknown) => void;
  initialCveRule?: string;
}) {
  const [lists, setLists] = useState<Watchlist[]>([]);
  const [inbox, setInbox] = useState<InboxItem[]>([]);
  const [unread, setUnread] = useState(0);
  const [name, setName] = useState("");
  const [cveRule, setCveRule] = useState(initialCveRule);
  useEffect(() => {
    if (initialCveRule) setCveRule(initialCveRule);
  }, [initialCveRule]);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const reload = useCallback(async () => {
    const [watchlistData, inboxData] = await Promise.all([
      api<Watchlist[]>("/watchlists"),
      api<{ items: InboxItem[]; unread: number }>("/watchlist-inbox?limit=40"),
    ]);
    setLists(watchlistData);
    setInbox(inboxData.items);
    setUnread(inboxData.unread);
  }, []);

  useEffect(() => {
    void reload().catch((e) => onError?.(e));
  }, [reload, onError]);

  return (
    <section className="grid gap-6">
      <div className={cn("surface")}>
        <div className={cn("section-heading")}>
          <span className="text-base font-semibold">Your lists</span>
          <small>Unread inbox: {unread}</small>
        </div>
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!name.trim()) return;
            setBusy(true);
            try {
              await api("/watchlists", {
                method: "POST",
                body: JSON.stringify({ name: name.trim() }),
              });
              setName("");
              await reload();
            } catch (err) {
              onError?.(err);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label className="grid gap-1 text-sm" htmlFor="new-watchlist-name">
            <span>New watchlist</span>
            <input
              id="new-watchlist-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Watchlist name"
              required
            />
          </label>
          <button className={cn("button")} type="submit" disabled={busy}>
            Create
          </button>
        </form>
        <ul className="mt-4 grid gap-2">
          {lists.map((list) => (
            <li key={list.id} className={cn("feed-card flat")}>
              <button
                type="button"
                className="flex w-full items-center justify-between gap-2 text-left"
                onClick={() => setSelected(selected === list.id ? null : list.id)}
              >
                <span className="font-semibold">{list.name}</span>
                <small className="text-muted">
                  {list.rule_count} rules · {list.enabled ? "active" : "paused"}
                </small>
              </button>
              {selected === list.id && (
                <form
                  className="mt-2 flex flex-wrap gap-2 border-t border-line pt-2"
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (!cveRule.trim()) return;
                    setBusy(true);
                    try {
                      await api(`/watchlists/${list.id}/rules`, {
                        method: "POST",
                        body: JSON.stringify({
                          rule_type: "cve_id",
                          value: cveRule.trim(),
                        }),
                      });
                      setCveRule("");
                      await reload();
                    } catch (err) {
                      onError?.(err);
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  <input
                    id={"watchlist-cve-rule-" + list.id}
                    aria-label={"CVE rule for " + list.name}
                    placeholder="CVE-2024-1234"
                    value={cveRule}
                    onChange={(e) => setCveRule(e.target.value)}
                    className="min-w-[12rem] flex-1"
                  />
                  <button className={cn("button secondary")} type="submit" disabled={busy}>
                    Add CVE rule
                  </button>
                  <button
                    type="button"
                    className={cn("text-button")}
                    onClick={async () => {
                      await api(`/watchlists/${list.id}`, {
                        method: "PATCH",
                        body: JSON.stringify({ enabled: !list.enabled }),
                      });
                      await reload();
                    }}
                  >
                    {list.enabled ? "Pause" : "Resume"}
                  </button>
                </form>
              )}
            </li>
          ))}
        </ul>
      </div>
      <div className={cn("surface")}>
        <h2 className="text-base font-semibold">Inbox</h2>
        {!inbox.length && (
          <p className="text-sm text-muted">No watchlist matches yet.</p>
        )}
        <ul className="grid gap-2">
          {inbox.map((item) => (
            <li
              key={item.id}
              className={
                cn("feed-card flat") + (item.read_at ? " opacity-80" : "")
              }
            >
              <InboxRow>
                <InboxDestination
                  item={item}
                  onOpenCve={onOpenCve}
                  onOpenReport={onOpenReport}
                />
                {!item.read_at && (
                  <button
                    type="button"
                    className={cn("icon-button")}
                    aria-label="Mark read"
                    onClick={async () => {
                      await api(`/watchlist-inbox/${item.id}/read`, {
                        method: "POST",
                        body: JSON.stringify({ read: true }),
                      });
                      await reload();
                    }}
                  >
                    <Icon name="check" />
                  </button>
                )}
              </InboxRow>
              {item.match_reasons.map((reason, index) => (
                <p key={index} className="text-xs text-muted">
                  {reason.reason}
                </p>
              ))}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function InboxDestination({
  item,
  onOpenCve,
  onOpenReport,
}: {
  item: InboxItem;
  onOpenCve: (cveId: string) => void;
  onOpenReport?: (itemId: string) => void;
}) {
  const catalog = Boolean(item.cve_id && item.catalog_available);
  const report = Boolean(item.item_id && onOpenReport);
  if (report && !catalog) {
    return (
      <button
        type="button"
        className="text-left text-sm text-accent"
        onClick={() => onOpenReport!(item.item_id!)}
      >
        <Bidi text={item.title} />
      </button>
    );
  }
  if (catalog && item.cve_id) {
    return (
      <span className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          className="font-mono text-sm text-accent"
          onClick={() => onOpenCve(item.cve_id!)}
        >
          {item.cve_id}
        </button>
        {report ? (
          <button
            type="button"
            className="text-sm text-accent"
            onClick={() => onOpenReport!(item.item_id!)}
          >
            Open report
          </button>
        ) : null}
      </span>
    );
  }
  if (report) {
    return (
      <button
        type="button"
        className="text-left text-sm text-accent"
        onClick={() => onOpenReport!(item.item_id!)}
      >
        <Bidi text={item.title} />
      </button>
    );
  }
  return <Bidi text={item.title} />;
}

function InboxRow({ children }: { children: ReactNode }) {
  return <div className="flex items-center justify-between gap-2">{children}</div>;
}