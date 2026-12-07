import { useEffect, useMemo, useRef, useState } from "react";
import type { Source } from "./api";
import { downloadExport, uploadImport } from "./api";
import { CISA_KEV_FEED_URL } from "./cveCatalogSync";
import { platforms, PlatformBadge, sourcePlatformKind } from "./Platform";
import { Bidi } from "./visuals";
import { cn } from "./ui";

function FilePicker({
  name,
  accept,
  required,
  resetToken = 0,
}: {
  name: string;
  accept: string;
  required?: boolean;
  resetToken?: number;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [chosen, setChosen] = useState("No file chosen");
  useEffect(() => {
    setChosen("No file chosen");
    if (inputRef.current) inputRef.current.value = "";
  }, [resetToken]);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <input
        ref={inputRef}
        id={name}
        name={name}
        type="file"
        accept={accept}
        required={required}
        className="sr-only"
        onChange={(event) =>
          setChosen(event.target.files?.[0]?.name ?? "No file chosen")
        }
      />
      <button
        type="button"
        className={cn("button secondary")}
        onClick={() => inputRef.current?.click()}
      >
        Choose file
      </button>
      <span className="min-w-0 truncate text-sm text-muted">{chosen}</span>
    </div>
  );
}

function sourceGroup(source: Source): string {
  const kind = sourcePlatformKind(source.adapter_type);
  return kind === "nvd" ? "nvd" : kind;
}

function SourcePickerGroup({
  label,
  badgeKind,
  sources,
  allChecked,
  onGroupChange,
  onSourceToggle,
  selected,
  nested = false,
}: {
  label: string;
  badgeKind: string;
  sources: Source[];
  allChecked: boolean;
  onGroupChange: (checked: boolean) => void;
  onSourceToggle: (id: string, checked: boolean) => void;
  selected: string[];
  nested?: boolean;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div
      className={cn(nested ? "" : "source-collapse")}
      aria-label={label + " export selection"}
    >
      <div className="flex flex-wrap items-center gap-2">
        <label className={cn("check")}>
          <input
            type="checkbox"
            checked={allChecked}
            onChange={(event) => onGroupChange(event.target.checked)}
          />
          <PlatformBadge kind={badgeKind} />
          <span className="text-xs text-muted">({sources.length})</span>
        </label>
        <button
          type="button"
          className={cn("button secondary")}
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        >
          {open ? "Hide sources" : "Choose sources"}
        </button>
      </div>
      {open ? (
        <ul className="mt-2 grid gap-1 border-t border-line pt-2 ps-2 sm:ps-6">
          {sources.map((source) => (
            <li key={source.id}>
              <label className={cn("check")}>
                <input
                  type="checkbox"
                  checked={selected.includes(source.id)}
                  onChange={(event) => onSourceToggle(source.id, event.target.checked)}
                />
                <Bidi text={source.name} />
              </label>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export function AppExport({
  disabled,
  onError,
  onNotice,
}: {
  disabled?: boolean;
  onError: (error: unknown) => void;
  onNotice: (message: string) => void;
}) {
  const [passphrase, setPassphrase] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);

  return (
    <section className={cn("surface")} aria-labelledby="app-export-heading">
      <div className={cn("section-heading")}>
        <div>
          <h2 id="app-export-heading">Export entire Lantern</h2>
          <p className={cn("subtle")}>
            Encrypted snapshot of sources, intelligence, briefings, and settings.
            This export excludes sessions and private Telegram data. Store the passphrase separately.
          </p>
        </div>
      </div>
      <form
        className="grid max-w-xl gap-4 pb-6"
        onSubmit={async (event) => {
          event.preventDefault();
          if (passphrase.length < 14) {
            onError(new Error("Passphrase must be at least 14 characters"));
            return;
          }
          if (passphrase !== confirm) {
            onError(new Error("Passphrases do not match"));
            return;
          }
          setBusy(true);
          try {
            await downloadExport(
              "/exports/app",
              { passphrase },
              "lantern-backup.lantern",
            );
            onNotice("Full backup downloaded.");
            setPassphrase("");
            setConfirm("");
          } catch (error) {
            onError(error);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label className="grid gap-1.5 text-sm font-medium">
          <span>Backup passphrase</span>
          <input
            type="password"
            autoComplete="new-password"
            value={passphrase}
            onChange={(event) => setPassphrase(event.target.value)}
            minLength={14}
            required
          />
        </label>
        <label className="grid gap-1.5 text-sm font-medium">
          <span>Confirm passphrase</span>
          <input
            type="password"
            autoComplete="new-password"
            value={confirm}
            onChange={(event) => setConfirm(event.target.value)}
            minLength={14}
            required
          />
        </label>
        <div className="mt-2">
          <button className={cn("button")} type="submit" disabled={disabled || busy}>
            Download encrypted backup
          </button>
        </div>
      </form>
      <AppImport disabled={disabled} onError={onError} onNotice={onNotice} />
    </section>
  );
}

function AppImport({
  disabled,
  onError,
  onNotice,
}: {
  disabled?: boolean;
  onError: (error: unknown) => void;
  onNotice: (message: string) => void;
}) {
  const [passphrase, setPassphrase] = useState("");
  const [confirmText, setConfirmText] = useState("");
  const [busy, setBusy] = useState(false);

  return (
    <form
      className="grid max-w-xl gap-3 border-t border-line pt-6"
      onSubmit={async (event) => {
        event.preventDefault();
        const fileInput = event.currentTarget.elements.namedItem(
          "backup-file",
        ) as HTMLInputElement;
        const file = fileInput.files?.[0];
        if (!file) {
          onError(new Error("Choose a .lantern backup file"));
          return;
        }
        if (passphrase.length < 14) {
          onError(new Error("Passphrase must be at least 14 characters"));
          return;
        }
        if (confirmText !== "REPLACE") {
          onError(new Error('Type REPLACE to confirm replacing all local data'));
          return;
        }
        setBusy(true);
        try {
          const form = new FormData();
          form.append("file", file);
          form.append("passphrase", passphrase);
          form.append("confirm", confirmText);
          const result = await uploadImport<{ message: string }>(
            "/imports/app",
            form,
          );
          onNotice(result.message);
          setPassphrase("");
          setConfirmText("");
          fileInput.value = "";
          window.location.href = "/";
        } catch (error) {
          if (
            error instanceof Error &&
            error.message.toLowerCase().includes("restore operator")
          ) {
            onError(
              new Error(
                "This deployment requires the operator restore command instead of the web import.",
              ),
            );
          } else {
            onError(error);
          }
        } finally {
          setBusy(false);
        }
      }}
    >
      <h3 className="text-[15px] font-semibold">Import entire Lantern</h3>
      <p className={cn("subtle")}>
        Replaces all application data in this database with the backup contents.
        Your current session ends; sign in with the restored admin account afterward.
        In hardened Docker deployments, full restore is disabled here; use the
        compose <code className="text-xs">restore</code> tool profile and{" "}
        <code className="text-xs">restore-backup</code> CLI instead.
      </p>
      <label className="grid gap-1 text-[13px]" htmlFor="backup-file">
        <span>Backup file (.lantern)</span>
        <FilePicker
          name="backup-file"
          accept=".lantern,application/octet-stream"
          required
        />
      </label>
      <label className="grid gap-1 text-[13px]">
        <span>Backup passphrase</span>
        <input
          type="password"
          autoComplete="off"
          value={passphrase}
          onChange={(event) => setPassphrase(event.target.value)}
          minLength={14}
          required
        />
      </label>
      <label className="grid gap-1 text-[13px]">
        <span>Type REPLACE to confirm</span>
        <input
          value={confirmText}
          onChange={(event) => setConfirmText(event.target.value)}
          autoComplete="off"
          required
        />
      </label>
      <div>
        <button className={cn("button secondary")} type="submit" disabled={disabled || busy}>
          Import encrypted backup
        </button>
      </div>
    </form>
  );
}

export function SourceExport({
  sources,
  disabled,
  onError,
  onNotice,
  onImported,
  admin,
}: {
  sources: Source[];
  disabled?: boolean;
  onError: (error: unknown) => void;
  onNotice: (message: string) => void;
  onImported: () => Promise<void>;
  admin: boolean;
}) {
  const [sourceIds, setSourceIds] = useState<string[]>([]);
  const [includeKevCatalog, setIncludeKevCatalog] = useState(false);
  const [busy, setBusy] = useState(false);

  const grouped = useMemo(() => {
    const map = new Map<string, Source[]>();
    for (const [kind] of platforms) {
      map.set(
        kind,
        sources.filter((source) => sourceGroup(source) === kind),
      );
    }
    return map;
  }, [sources]);
  const catalogSources = useMemo(
    () => sources.filter((source) => source.adapter_type === "nvd"),
    [sources],
  );

  function setGroup(kind: string, checked: boolean) {
    const ids = (grouped.get(kind) ?? []).map((source) => source.id);
    setSourceIds((current) =>
      checked
        ? [...new Set([...current, ...ids])]
        : current.filter((id) => !ids.includes(id)),
    );
  }

  function toggleSource(id: string, checked: boolean) {
    setSourceIds((current) =>
      checked ? [...new Set([...current, id])] : current.filter((value) => value !== id),
    );
  }

  const exportGroups = platforms
    .map(([kind]) => kind)
    .filter((kind) => {
      const section = grouped.get(kind) ?? [];
      return (
        section.length > 0 && section.every((source) => sourceIds.includes(source.id))
      );
    });

  return (
    <section className={cn("surface")} aria-labelledby="source-export-heading">
      <div className={cn("section-heading")}>
        <div>
          <h2 id="source-export-heading">Export source configuration</h2>
          <p className={cn("subtle")}>
            Select platform groups and individual sources. The JSON file contains only
            source settings (name, URL, adapter, interval, enabled) for importing into
            another Lantern instance. It does not include collected reports or AI output.
          </p>
        </div>
      </div>
      <div className="grid gap-4">
        <div
          className={cn("source-collapse")}
          aria-labelledby="cve-catalog-export-heading"
        >
          <h3 id="cve-catalog-export-heading" className="mb-3 text-sm font-semibold">
            CVE catalog
          </h3>
          {catalogSources.length > 0 ? (
            <SourcePickerGroup
              nested
              label="NVD catalog sources"
              badgeKind="cve"
              sources={catalogSources}
              allChecked={catalogSources.every((source) =>
                sourceIds.includes(source.id),
              )}
              selected={sourceIds}
              onGroupChange={(checked) => {
                const ids = catalogSources.map((source) => source.id);
                setSourceIds((current) =>
                  checked
                    ? [...new Set([...current, ...ids])]
                    : current.filter((id) => !ids.includes(id)),
                );
              }}
              onSourceToggle={toggleSource}
            />
          ) : (
            <p className="mb-2 text-xs text-muted">No NVD catalog sources configured.</p>
          )}
          <label className={cn("check mt-2 border-t border-line pt-2")}>
            <input
              type="checkbox"
              checked={includeKevCatalog}
              onChange={(e) => setIncludeKevCatalog(e.target.checked)}
            />
            <PlatformBadge kind="kev" />
            <span className="min-w-0 text-xs wrap-anywhere">
              catalog sync (<bdi dir="ltr">{CISA_KEV_FEED_URL}</bdi>)
            </span>
          </label>
        </div>
        {platforms.map(([kind, label]) => {
          const sectionSources = grouped.get(kind) ?? [];
          if (!sectionSources.length) return null;
          const allChecked = sectionSources.every((source) =>
            sourceIds.includes(source.id),
          );
          return (
            <SourcePickerGroup
              key={kind}
              label={label + " export selection"}
              badgeKind={kind}
              sources={sectionSources}
              allChecked={allChecked}
              selected={sourceIds}
              onGroupChange={(checked) => setGroup(kind, checked)}
              onSourceToggle={toggleSource}
            />
          );
        })}
        <div className="flex flex-wrap items-center gap-3">
          <button
            className={cn("button")}
            disabled={
              disabled || busy || (!sourceIds.length && !includeKevCatalog)
            }
            onClick={async () => {
              setBusy(true);
              try {
                await downloadExport(
                  "/exports/sources",
                  {
                    groups: exportGroups,
                    source_ids: sourceIds,
                    catalog_sync: includeKevCatalog ? ["kev"] : [],
                  },
                  "lantern-source-config.json",
                );
                const count =
                  sourceIds.length + (includeKevCatalog ? 1 : 0);
                onNotice(`Exported ${count} catalog/source selection(s).`);
              } catch (error) {
                onError(error);
              } finally {
                setBusy(false);
              }
            }}
          >
            Download source export
          </button>
          <span className="text-xs text-muted">
            {sourceIds.length} source{sourceIds.length === 1 ? "" : "s"} selected
          </span>
        </div>
        {admin && (
          <SourceImport
            disabled={disabled}
            onError={onError}
            onNotice={onNotice}
            onImported={onImported}
          />
        )}
      </div>
    </section>
  );
}

function SourceImport({
  disabled,
  onError,
  onNotice,
  onImported,
}: {
  disabled?: boolean;
  onError: (error: unknown) => void;
  onNotice: (message: string) => void;
  onImported: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [fileReset, setFileReset] = useState(0);

  return (
    <form
      className="grid max-w-xl gap-3 border-t border-line pt-4"
      onSubmit={async (event) => {
        event.preventDefault();
        const fileInput = event.currentTarget.elements.namedItem(
          "source-file",
        ) as HTMLInputElement;
        const file = fileInput.files?.[0];
        if (!file) {
          onError(new Error("Choose a JSON source export"));
          return;
        }
        setBusy(true);
        try {
          const form = new FormData();
          form.append("file", file);
          const result = await uploadImport<{
            sources_created: number;
            sources_updated: number;
          }>("/imports/sources", form);
          onNotice(
            `Import complete: ${result.sources_created} new source(s), ${result.sources_updated} updated.`,
          );
          setFileReset((token) => token + 1);
          await onImported();
        } catch (error) {
          onError(error);
        } finally {
          setBusy(false);
        }
      }}
    >
      <h3 className="text-[15px] font-semibold">Import source configuration</h3>
      <p className={cn("subtle")}>
        Upload a Lantern JSON source configuration export. Existing sources match by URL;
        new sources are added with fresh health and schedule state on this instance.
      </p>
      <label className="grid gap-1 text-[13px]" htmlFor="source-file">
        <span>Source export (.json)</span>
        <FilePicker
          name="source-file"
          accept=".json,application/json"
          required
          resetToken={fileReset}
        />
      </label>
      <div>
        <button className={cn("button secondary")} type="submit" disabled={disabled || busy}>
          Import source bundle
        </button>
      </div>
    </form>
  );
}
