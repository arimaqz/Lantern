import { useCallback, useEffect, useState } from "react";
import { api, type Source, type Job } from "./api";
import { waitForJob } from "./DailySummary";
import { cn } from "./ui";
import { Icon } from "./visuals";

interface Status {
  configured: boolean;
  state: string;
  revision: string | null;
  manager_available: boolean;
  safe_error_code: string | null;
}
interface Queued {
  job_id: string;
  revision: string;
  state: string;
}
const labels: Record<string, string> = {
  ready: "Saved · service reloaded",
  queued: "Change queued",
  applying: "Reloading service",
  failed: "Update failed",
  removed: "No token configured",
  needs_token: "Replacement needed",
  not_configured: "No token configured",
  existing: "Token configured",
};
export function XCredentials({
  sources,
  onChanged,
}: {
  sources: Source[];
  onChanged: () => Promise<void>;
}) {
  const [status, setStatus] = useState<Status | null>(null),
    [token, setToken] = useState(""),
    [busy, setBusy] = useState(false),
    [message, setMessage] = useState(""),
    [error, setError] = useState(""),
    [remove, setRemove] = useState(false),
    [sourceId, setSourceId] = useState(
      sources.find((s) => s.enabled)?.id || sources[0]?.id || "",
    );
  const load = useCallback(async () => {
    const value = await api<Status>("/x-credentials");
    setStatus(value);
    return value;
  }, []);
  useEffect(() => {
    let active = true;
    const poll = () => {
      api<Status>("/x-credentials")
        .then((s) => {
          if (active) setStatus(s);
        })
        .catch(() => {
          if (active) setError("Could not check X authentication status.");
        });
    };
    poll();
    const timer = setInterval(poll, 5000);

    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);
  const selected = sources.find((s) => s.id === sourceId) || sources[0];
  async function test(reconnect = false) {
    if (!selected) return;
    setMessage("Testing the selected X source…");
    const job = await api<Job>(
      "/sources/" + selected.id + (reconnect ? "/reconnect" : "/refresh"),
      {
        method: "POST",
      },
    );
    await waitForJob(job, setMessage, {
      x_auth_required:
        "X rejected this session. Sign in to X manually and enter a fresh auth_token.",
      dependency_unavailable:
        "The local social service or X could not be reached. Check source health and try again.",
      dependency_timeout:
        "The X source refresh timed out. Check its retry status in Sources.",
      upstream_429:
        "X is rate limiting this source. Wait for its scheduled retry.",
    });
    await onChanged();
    setMessage(
      "X connection verified. The selected source refreshed successfully.",
    );
  }
  async function apply(path: string, value?: string) {
    const replacing = value !== undefined;
    setBusy(true);
    setError("");
    setMessage("Saving the local authentication change…");
    setRemove(false);
    try {
      const queued = await api<Queued>(path, {
        method: "POST",
        ...(value === undefined
          ? {}
          : { body: JSON.stringify({ token: value }) }),
      });
      value = undefined;
      if (replacing) setToken("");
      for (let i = 0; i < 100; i++) {
        const current = await load();
        if (current.revision !== queued.revision) {
          setMessage(
            "X authentication was updated by another administrator. Showing the latest status.",
          );
          return;
        }
        if (current.state === "failed")
          throw new Error(
            "The token change was saved, but the local X service could not reload. Start the social service and use Retry saved change.",
          );
        if (current.state === "removed") {
          setToken("");
          setMessage(
            "Token removed from Lantern. X collection now requires authentication.",
          );
          await onChanged();
          return;
        }
        if (current.state === "ready") {
          setToken("");
          setMessage("Token saved and the local X service reloaded.");
          if (replacing && selected?.enabled) await test();
          else await onChanged();
          return;
        }
        setMessage(
          current.manager_available
            ? current.state === "applying"
              ? "Reloading the local X service…"
              : "Authentication update queued…"
            : "Saved securely. Waiting for the local credential manager…",
        );
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
      setMessage(
        "The update is still pending. You can return later and check its status.",
      );
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : "X authentication could not be updated.",
      );
      await load().catch(() => {});
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className={cn("surface") + " space-y-3"} aria-label="X account authentication">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2>X authentication</h2>
        <span className={cn("tag")}>
          {status ? labels[status.state] || "Check status" : "Checking…"}
        </span>
      </div>
      <p className="text-[13px] text-muted">
        Paste the <code>auth_token</code> cookie value from your signed-in X
        account. This token is used by all X sources in this workspace. It is
        stored locally and cannot be viewed after saving.
      </p>
      <form
        className="grid gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void apply("/x-credentials", token.trim());
        }}
      >
        <label>
          X auth_token
          <input
            type="password"
            name="x-auth-token"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            data-lpignore="true"
            data-1p-ignore="true"
            value={token}
            minLength={20}
            maxLength={512}
            disabled={busy}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Paste the token value only"
            required
          />
        </label>
        <small>
          Enter the value only, without <code>auth_token=</code> or other
          cookies. Browser sign-in and account challenges remain manual.
        </small>
        {sources.length > 1 && (
          <label>
            Source to test
            <select
              aria-label="X source to test"
              value={selected?.id || ""}
              onChange={(e) => setSourceId(e.target.value)}
              disabled={busy}
            >
              {sources.map((s) => (
                <option key={s.id} value={s.id} dir="auto">
                  {s.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className={cn("row-actions")}>
          <button className={cn("button")} disabled={busy || !token.trim()}>
            {busy
              ? "Updating…"
              : selected?.enabled
                ? "Save and test"
                : "Save token"}
          </button>
          <button
            type="button"
            className={cn("button secondary")}
            disabled={
              busy ||
              !status?.configured ||
              !selected ||
              ["queued", "applying", "failed", "needs_token"].includes(
                status.state,
              )
            }
            onClick={async () => {
              setBusy(true);
              setError("");
              try {
                await test(true);
              } catch (e) {
                setError(
                  e instanceof Error ? e.message : "X connection test failed.",
                );
              } finally {
                setBusy(false);
              }
            }}
          >
            Reconnect and test
          </button>
          <button
            type="button"
            className={cn("text-button")}
            disabled={busy}
            onClick={() => {
              load().catch(() => setError("Could not check status."));
            }}
          >
            <Icon name="refresh" />
            Check status
          </button>
        </div>
      </form>
      {status && !status.manager_available && (
        <p className="text-xs text-muted">
          The local credential manager is offline. Saved changes stay queued
          until it returns.
        </p>
      )}
      {status?.safe_error_code && (
        <p className="text-xs text-failure">
          {status.state === "needs_token"
            ? "The saved credential is unavailable on this server. Enter a replacement token."
            : "The saved change could not be applied. Retry it after the local social service is running."}
        </p>
      )}
      {status?.state === "failed" && (
        <button
          className={cn("button secondary")}
          disabled={busy}
          onClick={() => apply("/x-credentials/retry")}
        >
          Retry saved change
        </button>
      )}
      {status?.configured && !remove && (
        <button
          className={cn("text-button")}
          disabled={busy}
          onClick={() => setRemove(true)}
        >
          Remove token from Lantern
        </button>
      )}
      {remove && (
        <div className="rounded-lg border border-line bg-raised p-3">
          <p>
            Remove this token from Lantern? X sources will need authentication
            again. This does not sign you out of X in your browser.
          </p>
          <div className={cn("row-actions")}>
            <button
              className={cn("button secondary")}
              disabled={busy}
              onClick={() => apply("/x-credentials/remove")}
            >
              Confirm removal
            </button>
            <button
              className={cn("text-button")}
              onClick={() => setRemove(false)}
            >
              Keep token
            </button>
          </div>
        </div>
      )}
      {message && (
        <p role="status" className="text-[13px] text-muted">
          {message}
        </p>
      )}
      {error && (
        <p role="alert" className="text-[13px] text-failure">
          {error}
        </p>
      )}
    </section>
  );
}
