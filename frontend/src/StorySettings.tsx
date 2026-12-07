import { cn } from "./ui";
import { useEffect, useState } from "react";
import { api, type AI, type StoryConfig } from "./api";
export function StorySettings({
  active,
  onError,
  onChanged,
}: {
  active: AI | null;
  onError: (e: unknown) => void;
  onChanged: () => Promise<void>;
}) {
  const [config, setConfig] = useState<StoryConfig | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [busy, setBusy] = useState(false),
    [notice, setNotice] = useState("");
  const [connection, setConnection] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<StoryConfig>("/ai/story-config", { signal: controller.signal })
      .then(setConfig)
      .catch((error) => {
        if (controller.signal.aborted) return;
        setLoadFailed(true);
        onError(error);
      });
    return () => controller.abort();
  }, [onError]);
  if (!config) {
    return (
      <section className={cn("surface settings")}>
        <h2>Story grouping</h2>
        <p role="status">
          {loadFailed ? "Story settings are unavailable." : "Loading story settings…"}
        </p>
      </section>
    );
  }
  return (
    <section className={cn("surface settings")}>
      <h2>Story grouping</h2>
      <p className={cn("subtle")}>
        Choose how Lantern decides whether reports cover the same event. You can
        correct each decision in the reader.
      </p>
      <div className={cn("setting-row")}>
        <label htmlFor="story-mode">Classification method</label>
        <select
          id="story-mode"
          value={config.mode}
          onChange={(e) =>
            setConfig({
              ...config,
              mode: e.target.value as StoryConfig["mode"],
            })
          }
        >
          <option value="llm">Single LLM · classification and summaries</option>
          <option value="decision">
            Decision model + LLM · separate roles
          </option>
        </select>
      </div>
      {config.mode === "llm" ? (
        <p>
          Uses the active model:{" "}
          {active?.enabled ? active.model : "Select a local model above"}.
        </p>
      ) : (
        <>
          <div className={cn("setting-row")}>
            <label htmlFor="decision-model">Decision model</label>
            <select
              id="decision-model"
              value={config.decision_model}
              onChange={() => {}}
            >
              <option value="multilingual">Laya Multilingual</option>
            </select>
          </div>
          <p className={cn("subtle")}>
            Requires a running local Laya service configured by the operator.
            Summaries use {active?.model || "the selected LLM"}. Models are
            never downloaded automatically.
          </p>
          <button
            className={cn("button secondary")}
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                const result = await api<{
                  status: string;
                }>("/ai/decision-status");
                setConnection(
                  result.status === "available"
                    ? "Local Laya service is reachable. Model accuracy still needs evaluation."
                    : "Laya " +
                        result.status.replaceAll("_", " ") +
                        ". Start the local service before classifying.",
                );
              } catch (e) {
                onError(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            Check Laya connection
          </button>
          {connection && <p role="status">{connection}</p>}
        </>
      )}
      <div className={cn("setting-row")}>
        <label className={cn("check")}>
          <input
            type="checkbox"
            checked={config.automatic}
            onChange={(e) =>
              setConfig({ ...config, automatic: e.target.checked })
            }
          />
          Automatically classify newly collected posts
        </label>
      </div>
      <p className={cn("footnote")}>
        Experimental: a model score does not prove a match. Only strong
        same-event suggestions are grouped; related subjects remain separate.
        Start with manual classification to check accuracy.
      </p>
      <button
        className={cn("button")}
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await api("/ai/story-config", {
              method: "POST",
              body: JSON.stringify({
                mode: config.mode,
                decision_model: config.decision_model,
                automatic: config.automatic,
              }),
            });
            setNotice("Story settings saved.");
            await onChanged();
          } catch (e) {
            onError(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        Save grouping settings
      </button>
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}
