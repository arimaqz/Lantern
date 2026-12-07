import { cn } from "./ui";
import { useCallback, useState } from "react";
import { api, type AI } from "./api";
interface Models {
  provider: string;
  status: string;
  models: string[];
}
function preferredModel(data: Models, active: AI | null, provider: string) {
  if (
    active?.enabled &&
    active.provider === provider &&
    data.models.includes(active.model)
  ) {
    return active.model;
  }
  return data.models[0] ?? "";
}
export function AISettings({
  active,
  onChanged,
  onError,
}: {
  active: AI | null;
  onChanged: () => Promise<void>;
  onError: (e: unknown) => void;
}) {
  const [provider, setProvider] = useState(
      active?.enabled ? active.provider : "ollama",
    ),
    [models, setModels] = useState<Models | null>(null),
    [model, setModel] = useState(""),
    [busy, setBusy] = useState(false),
    [checkNotice, setCheckNotice] = useState<string | null>(null);
  const checkModels = useCallback(async () => {
    setBusy(true);
    setCheckNotice(null);
    try {
      const data = await api<Models>(
        "/ai/models?provider=" + encodeURIComponent(provider),
      );
      setModels(data);
      setModel(preferredModel(data, active, provider));
      if (data.status === "available") {
        setCheckNotice(
          data.models.length
            ? `${data.models.length} model${data.models.length === 1 ? "" : "s"} available`
            : "No models installed on this server",
        );
      } else {
        setCheckNotice(data.status.replaceAll("_", " "));
      }
    } catch (e) {
      onError(e);
      setModels(null);
      setModel("");
      setCheckNotice("Could not reach this provider. Check that it is running.");
    } finally {
      setBusy(false);
    }
  }, [active, onError, provider]);
  return (
    <section className={cn("source-form border-t border-line pt-4 mt-4")}>
      <h2>Local models</h2>
      <p className={cn("subtle")}>
        Select a local server, check its models, then choose which model Lantern
        uses. Model downloads and server installation stay under your control.
      </p>
      <div className={cn("ai-config")}>
        <label>
          Provider
          <select
            aria-label="Provider"
            value={provider}
            onChange={(e) => {
              setProvider(e.target.value);
              setModels(null);
              setModel("");
              setCheckNotice(null);
            }}
          >
            <option value="ollama">Ollama</option>
            <option value="lmstudio">LM Studio</option>
            <option value="unsloth">Unsloth Desktop</option>
          </select>
        </label>
        <button
          type="button"
          className={cn("button secondary shrink-0")}
          disabled={busy}
          onClick={() => void checkModels()}
        >
          {busy ? "Checking…" : "Check local models"}
        </button>
        <label>
          Model
          <select
            aria-label="Model"
            value={model}
            onChange={(e) => setModel(e.target.value)}
            disabled={!models?.models.length}
          >
            <option value="">
              {models ? "Select a model" : "Check models first"}
            </option>
            {models?.models.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className={cn("button shrink-0")}
          disabled={busy || !model}
          onClick={async () => {
            setBusy(true);
            try {
              await api("/ai/selection", {
                method: "POST",
                body: JSON.stringify({ provider, model }),
              });
              await onChanged();
              setCheckNotice(`Using ${provider} · ${model}`);
            } catch (e) {
              onError(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          Use this model
        </button>
      </div>
      {checkNotice && (
        <p className={cn("preview-result")} role="status">
          {checkNotice}
        </p>
      )}
      {provider === "unsloth" && (
        <p className={cn("footnote")}>
          Unsloth needs an operator-mounted API key and server-side tools
          disabled. Setup instructions are in the local models guide.
        </p>
      )}
      <div className={cn("setting-row")}>
        <div>
          <strong>Active connection</strong>
          <p>
            {active?.enabled
              ? `${active.provider} · ${active.model}`
              : "AI disabled"}
          </p>
        </div>
        <button
          type="button"
          className={cn("button secondary shrink-0")}
          disabled={!active?.enabled}
          onClick={async () => {
            try {
              await api("/ai/selection", {
                method: "POST",
                body: JSON.stringify({ provider: "disabled", model: "" }),
              });
              await onChanged();
            } catch (e) {
              onError(e);
            }
          }}
        >
          Turn AI off
        </button>
      </div>
    </section>
  );
}
