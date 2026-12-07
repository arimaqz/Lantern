import { useState } from "react";
import { downloadExport, uploadImport } from "./api";
import { FilePicker } from "./FilePicker";
import { cn } from "./ui";

type Preview = {
  new: { name: string; url: string; folder_path: string[] }[];
  duplicates: { url: string; existing_name: string }[];
  duplicates_in_file: string[];
  title_updates: {
    url: string;
    existing_name: string;
    proposed_name: string;
    enabled: boolean;
  }[];
  invalid: { url: string; reason: string }[];
  folder_note: string;
};

export function OpmlImport({
  onDone,
  rssSourceIds,
}: {
  onDone: () => void;
  rssSourceIds: string[];
}) {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");

  async function runPreview(file: File) {
    setBusy(true);
    setStatus("");
    try {
      const body = new FormData();
      body.append("file", file);
      setPreview(await uploadImport<Preview>("/imports/sources/opml/preview", body));
    } catch {
      setPreview(null);
      setStatus("Could not preview this OPML file.");
    } finally {
      setBusy(false);
    }
  }

  async function apply(updateExisting: boolean) {
    const file = selectedFile;
    if (!file) return;
    setBusy(true);
    try {
      const body = new FormData();
      body.append("file", file);
      body.append("update_existing", updateExisting ? "true" : "false");
      const result = await uploadImport<{
        created: number;
        skipped: number;
        updated: number;
      }>("/imports/sources/opml", body);
      setStatus(
        `Committed ${result.created} new source(s); ${result.updated} title update(s); ${result.skipped} skipped.`,
      );
      onDone();
    } catch {
      setStatus("Import did not complete.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className={cn("source-collapse mb-4")}>
      <summary className="cursor-pointer text-sm font-medium">OPML import / export</summary>
      <div className="mt-2 space-y-2 text-sm">
        <p className="text-muted">{preview?.folder_note || "RSS and Atom feeds only."}</p>
        <div className="flex flex-wrap items-center gap-2">
          <FilePicker
            id="opml-import-file"
            accept=".opml,.xml,text/xml"
            disabled={busy}
            onChosen={(file) => {
              setSelectedFile(file);
              void runPreview(file);
            }}
          />
          <button
            type="button"
            className={cn("button secondary shrink-0")}
            disabled={busy || !rssSourceIds.length}
            onClick={() =>
              downloadExport(
                "/exports/sources/opml",
                { source_ids: rssSourceIds },
                "lantern-subscriptions.opml",
              )
            }
          >
            Export RSS/Atom (OPML)
          </button>
        </div>
        {busy && <p role="status">Working…</p>}
        {preview && (
          <div className="rounded border border-line p-2">
            <p>{preview.new.length} new feed(s) to import</p>
            {preview.duplicates_in_file.length > 0 && (
              <p className="text-muted">
                {preview.duplicates_in_file.length} duplicate URL(s) ignored inside file
              </p>
            )}
            <p className="text-muted">{preview.duplicates.length} already stored</p>
            {preview.title_updates.length > 0 && (
              <ul className="mt-1 text-xs">
                {preview.title_updates.map((row) => (
                  <li key={row.url}>
                    Rename “{row.existing_name}” → “{row.proposed_name}”
                    {row.enabled ? "" : " (stays paused)"}
                  </li>
                ))}
              </ul>
            )}
            {preview.invalid.map((row) => (
              <p key={row.url} className="text-xs text-muted">
                Skipped {row.url}: {row.reason}
              </p>
            ))}
            <ImportActions
              busy={busy}
              canImport={preview.new.length > 0}
              canUpdate={preview.title_updates.length > 0}
              onApply={apply}
            />
          </div>
        )}
        {status && <p role="status">{status}</p>}
      </div>
    </details>
  );
}

function ImportActions({
  busy,
  canImport,
  canUpdate,
  onApply,
}: {
  busy: boolean;
  canImport: boolean;
  canUpdate: boolean;
  onApply: (update: boolean) => void;
}) {
  return (
    <div className="mt-2 flex flex-wrap gap-2">
      <button
        type="button"
        className={cn("button")}
        disabled={busy || !canImport}
        onClick={() => onApply(false)}
      >
        Import new feeds
      </button>
      <button
        type="button"
        className={cn("text-button")}
        disabled={busy || !canUpdate}
        onClick={() => onApply(true)}
      >
        Update existing titles
      </button>
    </div>
  );
}