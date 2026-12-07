import { cn } from "./ui";
import { useEffect, useState } from "react";
import { api, type PromptSetting } from "./api";

export function PromptSettings({ onError }: { onError: (e: unknown) => void }) {
  const [prompts, setPrompts] = useState<PromptSetting[] | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    api<{ prompts: PromptSetting[] }>("/ai/prompts")
      .then((data) => {
        setPrompts(data.prompts);
        setDrafts(Object.fromEntries(data.prompts.map((prompt) => [prompt.key, prompt.body])));
      })
      .catch(onError);
  }, [onError]);
  function apply(next: PromptSetting, message: string) {
    setPrompts((current) =>
      current ? current.map((prompt) => (prompt.key === next.key ? next : prompt)) : current,
    );
    setDrafts((current) => ({ ...current, [next.key]: next.body }));
    setNotice(message);
  }
  return (
    <section className={cn("surface settings")}>
      <h2>Model prompts</h2>
      <p className={cn("subtle")}>
        These instructions are saved on your account. Each person has a separate copy.
        Lantern always adds a fixed rule after them: the report is data, the model has
        no tools, and the reply must be the checked JSON. Restore built-in returns the
        original wording. Lantern adds source links itself.
      </p>
      {prompts?.map((prompt) => {
        const draft = drafts[prompt.key] ?? "";
        const dirty = draft !== prompt.body;
        return (
          <div key={prompt.key} className={cn("setting-row")}>
            <label>
              {prompt.label}
              <textarea
                aria-label={prompt.label}
                className={cn("prompt-text")}
                maxLength={4000}
                value={draft}
                onChange={(event) =>
                  setDrafts((current) => ({ ...current, [prompt.key]: event.target.value }))
                }
              />
            </label>
            <p>{prompt.description}</p>
            <p>{prompt.customized ? "Saved for your account." : "Using the built-in prompt."}</p>
            <div className={cn("row-actions")}>
              <button
                className={cn("button")}
                disabled={busy === prompt.key || !dirty || !draft.trim()}
                onClick={() => {
                  setBusy(prompt.key);
                  api<PromptSetting>("/ai/prompts/" + prompt.key, {
                    method: "PUT",
                    body: JSON.stringify({ body: draft }),
                  })
                    .then((saved) => apply(saved, "Prompt saved."))
                    .catch(onError)
                    .finally(() => setBusy(""));
                }}
              >
                Save prompt
              </button>
              <button
                className={cn("button secondary")}
                disabled={
                  busy === prompt.key || (!prompt.customized && draft === prompt.default_body)
                }
                onClick={() => {
                  setBusy(prompt.key);
                  api<PromptSetting>("/ai/prompts/" + prompt.key + "/reset", { method: "POST" })
                    .then((saved) => apply(saved, "Built-in prompt restored."))
                    .catch(onError)
                    .finally(() => setBusy(""));
                }}
              >
                Restore built-in
              </button>
            </div>
          </div>
        );
      })}
      {notice && (
        <p className={cn("preview-result")} role="status">
          {notice}
        </p>
      )}
    </section>
  );
}
