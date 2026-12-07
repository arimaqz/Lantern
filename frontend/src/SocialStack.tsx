import { useCallback, useEffect, useState } from "react";
import { ApiError, api } from "./api";
import { cn } from "./ui";
import { Icon } from "./visuals";

interface StackStatus {
  health: string;
  operation: string | null;
  url: string | null;
  manager_available: boolean;
  safe_error_code: string | null;
}

const healthLabel: Record<string, string> = {
  healthy: "Healthy",
  unreachable: "Not running",
  setup_required: "Not prepared",
  key_rejected: "Gateway key rejected",
  invalid_endpoint: "Endpoint not allowed",
};

function healthBadgeClass(health: string): string {
  if (health === "healthy") return "health-badge healthy";
  if (health === "unverified") return "health-badge";
  return "health-badge unavailable";
}

function healthSummary(health: string): string {
  if (health === "healthy") {
    return "RSSHub responded and is ready.";
  }
  const label = healthLabel[health] || health.replaceAll("_", " ");
  return `RSSHub is not healthy: ${label}.`;
}

function localMessage(e: unknown): string {
  if (e instanceof ApiError && e.status === 404) {
    return "RSSHub controls are not available in the running Lantern process. Restart Lantern, then check again.";
  }
  return e instanceof Error ? e.message : "Could not check RSSHub.";
}

export function SocialStack() {
  const [status, setStatus] = useState<StackStatus | null>(null),
    [busy, setBusy] = useState(false),
    [checking, setChecking] = useState(false),
    [checkMessage, setCheckMessage] = useState(""),
    [error, setError] = useState("");
  const load = useCallback(async () => {
    const value = await api<StackStatus>("/social-stack");
    setStatus(value);
    setError("");
    return value;
  }, []);
  const checkHealth = useCallback(async () => {
    setChecking(true);
    setError("");
    setCheckMessage("");
    try {
      const value = await load();
      setCheckMessage(healthSummary(value.health));
    } catch (e) {
      setError(localMessage(e));
      setCheckMessage("");
    } finally {
      setChecking(false);
    }
  }, [load]);
  useEffect(() => {
    let active = true;
    const poll = () => {
      api<StackStatus>("/social-stack")
        .then((value) => {
          if (!active) return;
          setStatus(value);
          setError("");
        })
        .catch((e) => {
          if (active) setError(localMessage(e));
        });
    };
    poll();
    const timer = setInterval(poll, 5000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);
  async function act(action: "start" | "stop") {
    setBusy(true);
    setError("");
    try {
      await api("/social-stack/" + action, { method: "POST" });
      await load();
    } catch (e) {
      setError(localMessage(e));
    } finally {
      setBusy(false);
    }
  }
  const working = status?.operation === "starting" || status?.operation === "stopping";
  return (
    <section className={cn("surface")} aria-label="RSSHub">
      <div className={cn("section-heading")}>
        <div>
          <h2>RSSHub</h2>
          <p className={cn("subtle")}>
            Telegram and X sources use this local gateway. RSS feeds keep
            working when it is stopped. Docker Desktop has to be running before
            a start.
          </p>
        </div>
        <span
          className={cn(
            checking
              ? "tag"
              : status?.health
                ? healthBadgeClass(status.health)
                : "tag",
          )}
          role="status"
        >
          {checking
            ? "Checking…"
            : status?.operation === "starting"
              ? "Starting…"
              : status?.operation === "stopping"
                ? "Stopping…"
                : status
                  ? healthLabel[status.health] || status.health.replaceAll("_", " ")
                  : "Loading…"}
        </span>
      </div>
      <p>
        Gateway:{" "}
        {status ? (
          status.url ? (
            <bdi dir="ltr" className="font-mono text-sm">
              {status.url}
            </bdi>
          ) : (
            "Not configured"
          )
        ) : (
          "Checking…"
        )}
      </p>
      {status && !status.manager_available && (
        <p className="text-xs text-muted">
          The local social manager is offline. Start and stop stay queued until
          Lantern’s local processes are running.
        </p>
      )}
      {checkMessage && !checking && (
        <p
          className={cn(
            status?.health === "healthy" ? "text-success" : "text-failure",
          )}
          role="status"
          aria-live="polite"
        >
          {checkMessage}
        </p>
      )}
      {checking && (
        <p className="text-sm text-muted" role="status" aria-live="polite">
          Pinging the local RSSHub gateway…
        </p>
      )}
      {error && (
        <p className="text-xs text-failure" role="status">
          {error}
        </p>
      )}
      {status?.safe_error_code && status.health !== "healthy" && (
        <p className="text-xs text-failure" role="status">
          RSSHub did not start or stop. Check that Docker Desktop is running,
          then try again.
        </p>
      )}
      <div className={cn("row-actions")}>
        <button
          className={cn("button")}
          disabled={busy || working || status?.health === "healthy"}
          onClick={() => void act("start")}
        >
          Start
        </button>
        <button
          className={cn("button secondary")}
          disabled={busy || working || status?.health === "setup_required"}
          onClick={() => void act("stop")}
        >
          Stop
        </button>
        <button
          type="button"
          className={cn(checking ? "text-button text-muted" : "text-button")}
          disabled={busy || checking}
          aria-busy={checking}
          onClick={() => void checkHealth()}
        >
          <Icon name="refresh" />
          {checking ? "Checking…" : "Check health"}
        </button>
      </div>
    </section>
  );
}
