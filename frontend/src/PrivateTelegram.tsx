import { cn } from "./ui";
import { useCallback, useEffect, useState } from "react";
import { api, displayTime } from "./api";
import { Bidi, Icon } from "./visuals";
export interface PrivateConnection {
  enabled: boolean;
  status: string;
  safe_error_code: string | null;
  last_check_at: string | null;
  allowed_channels: { id: number; name: string }[];
}
export function PrivateTelegram({
  username,
  onError,
  onChanged,
}: {
  username: string;
  onError: (e: unknown) => void;
  onChanged: () => Promise<void>;
}) {
  const [config, setConfig] = useState<PrivateConnection | null>(null),
    [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setConfig(await api<PrivateConnection>("/private-telegram"));
  }, []);
  useEffect(() => {
    load().catch(onError);
  }, [load, onError]);
  return (
    <section className={cn("surface")}>
      <div className={cn("section-heading")}>
        <div>
          <h2>Private channel connection</h2>
          <p className={cn("subtle")}>
            Posts appear in your intelligence stream with a Private badge. They
            stay out of other accounts, AI requests, shared briefings and
            exports.
          </p>
        </div>
        <span className={cn("tag")}>
          {config?.status.replaceAll("_", " ") || "Checking…"}
        </span>
      </div>
      <p>
        Last checked:{" "}
        {config?.last_check_at ? displayTime(config.last_check_at) : "Not yet"}
      </p>
      {config?.safe_error_code && (
        <p role="status">{config.safe_error_code.replaceAll("_", " ")}</p>
      )}
      {config?.allowed_channels.length ? (
        <p>
          Allowed channels:{" "}
          <Bidi text={config.allowed_channels.map((c) => c.name).join(" · ")} />
        </p>
      ) : null}
      <div className={cn("row-actions")}>
        <button
          className={cn("button secondary")}
          disabled={busy}
          onClick={() => {
            load().then(onChanged).catch(onError);
          }}
        >
          <Icon name="refresh" />
          Check status
        </button>
        {config?.allowed_channels.length ? (
          <button
            className={cn("button secondary")}
            disabled={
              busy ||
              ["auth_required", "revoked", "access_revoked"].includes(
                config.status,
              )
            }
            onClick={async () => {
              setBusy(true);
              try {
                await api("/private-telegram", {
                  method: "PATCH",
                  body: JSON.stringify({ enabled: !config.enabled }),
                });
                await load();
                await onChanged();
              } catch (e) {
                onError(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            {config.enabled ? "Pause collection" : "Resume collection"}
          </button>
        ) : null}
      </div>
      <details open={!config?.allowed_channels.length}>
        <summary>Set up or change private channels</summary>
        <p>
          Run these from the project folder in PowerShell. Enter credentials
          and authorization codes only in that local terminal. The setup wizard
          lists private channels you already belong to and asks which ones to
          allow.
        </p>
        <div className={cn("command")}>
          <span>Set up</span>
          <pre>
            <code>
              {".\\scripts\\Start-PrivateTelegram.ps1 -Setup -Username " +
                "'" +
                username.replaceAll("'", "''") +
                "'"}
            </code>
          </pre>
        </div>
        <div className={cn("command")}>
          <span>Run the worker</span>
          <pre>
            <code>.\scripts\Start-PrivateTelegram.ps1</code>
          </pre>
        </div>
        <div className={cn("command")}>
          <span>Revoke this session and hide its stored posts</span>
          <pre>
            <code>
              {".\\scripts\\Start-PrivateTelegram.ps1 -Disconnect -Username " +
                "'" +
                username.replaceAll("'", "''") +
                "'"}
            </code>
          </pre>
        </div>
        <p className={cn("subtle")}>
          Requires your Telegram API ID and API hash from my.telegram.org. The
          session is encrypted locally. No attachments, joining, or sending.
          Keep this terminal running for collection.
        </p>
      </details>
    </section>
  );
}
