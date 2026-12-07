import { sourceLabel } from "./stories";
import { sourceErrorMessage } from "./sourceErrors";
import { XCredentials } from "./XCredentials";
import { cn } from "./ui";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  catalogSyncAsSource,
  cveCatalogSyncSources,
  CISA_KEV_FEED_URL,
  type CveCatalogSync,
} from "./cveCatalogSync";
import { CveSourcesPanel, KEV_BUSY_ID } from "./CveSourcesPanel";
import {
  ApiError,
  api,
  displayTime,
  safeLink,
  utcQueryInstant,
  type User,
  type AI,
  type Stats,
  type Source,
  type FeedItem,
  type Detail,
  type Briefing,
  type Relationship,
  type AiQueue,
  type Job,
  type StoryConfig,
} from "./api";
import { Bidi, direction, Icon, LanternMark } from "./visuals";
import { Dialog } from "./Dialog";
import { Reader } from "./Reader";
import { DailySummary, aiQueueStatus, waitForJob } from "./DailySummary";
import { SourceForm } from "./SourceForm";
import { SourceEdit } from "./SourceEdit";
import { SourceRemove } from "./SourceRemove";
import { BriefingRemove } from "./BriefingRemove";
import {
  PREF_COLUMNS,
  PREF_GROUP_STORIES,
  PREF_THEME,
  readPref,
  writePref,
} from "./prefs";
import { AISettings } from "./AISettings";
import { PromptSettings } from "./PromptSettings";
import { SocialStack } from "./SocialStack";
import { StorySettings } from "./StorySettings";
import { Schedules } from "./Schedules";
import { Jobs } from "./Jobs";
import { NotificationInbox } from "./NotificationInbox";
import { useNotifications } from "./notifications";
import {
  SourceOrigins,
  PlatformBadge,
  PlatformFilters,
  platforms,
  sourcePlatformKind,
} from "./Platform";
import { type PrivateConnection } from "./PrivateTelegram";
import { PrivateTelegram } from "./PrivateTelegram";
import { AppExport, SourceExport } from "./Exports";
import { CveOverviewRow, Cves, type CveRow } from "./Cves";
import { TodayCves } from "./TodayCves";
import { RecentKevCves } from "./RecentKevCves";
import { CveDetailPage } from "./CveDetailPage";
import { Watchlists } from "./Watchlists";
import { TimezoneSelect } from "./TimezoneSelect";
import { isValidTimezone } from "./timezones";
import { SourceRunHistory } from "./SourceRunHistory";
import { SinceBriefing } from "./SinceBriefing";
import { OpmlImport } from "./OpmlImport";
import { SavedCollectionControl } from "./SavedCollectionControl";
import { SourceVerifyingNote, SourceVerifyButton } from "./SourceVerifyControl";
import { People } from "./People";
import { ThemeSelect } from "./ThemeSelect";
import { isTheme, themes, type ThemeId } from "./themes";
import { SourceSectionAttention } from "./SourceSectionAttention";
import { summarizeSectionAttention } from "./sourceAttention";
import {
  briefingPointSourcePrefix,
  refAnchorId,
  refDisplayLabel,
} from "./briefingCitations";
const navigation = [
  ["overview", "Overview"],
  ["feed", "All intelligence"],
  ["cves", "CVEs"],
  ["watchlists", "Watchlists"],
  ["saved", "Saved items"],
  ["briefings", "Briefings"],
  ["sources", "Sources"],
  ["people", "People"],
  ["settings", "Settings"],
] as const;
type View = (typeof navigation)[number][0] | "cve";
type Filters = {
  view: View;
  q: string;
  source: string;
  source_kind: string;
  unread: boolean;
  period: string;
  attention: boolean;
  cve_period: string;
  cve_id: string;
  cve_sort: string;
  since_cutoff: string;
  since_as_of: string;
  collection: string;
};
const CVE_CATALOG_SCROLL = "lantern-cve-catalog-scroll";

function briefingKindLabel(kind: string): string {
  if (kind === "daily_summary") return "AI summary";
  if (kind === "title_digest") return "Title digest";
  return "Source digest";
}

function feedFiltersActive(filters: Filters, sinceWindow: boolean): boolean {
  return Boolean(
    filters.q ||
      filters.source ||
      filters.source_kind ||
      filters.unread ||
      sinceWindow ||
      (filters.period && filters.period !== "all"),
  );
}
const MOBILE_PRIMARY = new Set<View>(["overview", "feed", "cves", "saved"]);
function mobileNavLabel(id: View, full: string) {
  if (id === "feed") return "All";
  if (id === "saved") return "Saved";
  return full;
}
function navAccessibleName(
  id: View,
  label: string,
  stats: { saved: number; failed_sources: number },
): string {
  if (id === "saved" && stats.saved > 0) return `${label}, ${stats.saved}`;
  if (id === "sources" && stats.failed_sources > 0) {
    return `${label}, ${stats.failed_sources}`;
  }
  return label;
}
const SOURCE_KIND_PREFIX = "__kind:";
function sourceFilterSelectValue(filters: Filters) {
  if (filters.source) return filters.source;
  if (filters.source_kind) return SOURCE_KIND_PREFIX + filters.source_kind;
  return "";
}
type SettingsTab = "profile" | "ai" | "integrations" | "backup";

function readSettingsTab(): SettingsTab {
  const raw = new URLSearchParams(location.search).get("settings_tab");
  if (
    raw === "ai" ||
    raw === "integrations" ||
    raw === "backup" ||
    raw === "profile"
  ) {
    return raw;
  }
  return "profile";
}

function readFilters(): Filters {
  const p = new URLSearchParams(location.search);
  return {
    view:
      p.get("view") === "private"
        ? "sources"
        : p.get("view") === "cve"
          ? "cve"
          : navigation.some((n) => n[0] === p.get("view"))
            ? (p.get("view") as View)
            : "overview",
    q: p.get("q") || "",
    source: p.get("source") || "",
    source_kind: p.get("source_kind") || "",
    unread: p.get("unread") === "true",
    period: p.get("period") || "all",
    attention: p.get("attention") === "true",
    cve_period: p.get("cve_period") || "",
    cve_id: p.get("cve_id") || "",
    cve_sort: p.get("cve_sort") || "",
    since_cutoff: p.get("since_cutoff") || "",
    since_as_of: p.get("since_as_of") || "",
    collection: p.get("collection") || "",
  };
}
function ReaderLoading({ onClose }: { onClose: () => void }) {
  const body = (
    <>
      <div className={cn("reader-tools")}>
        <button
          type="button"
          className={cn("icon-button")}
          aria-label="Close reader"
          onClick={onClose}
        >
          <Icon name="close" />
        </button>
      </div>
      <p className={cn("empty")}>Loading report…</p>
    </>
  );
  if (window.innerWidth < 1024) {
    return (
      <Dialog title="Item reader" className="reader-mobile" onClose={onClose}>
        {body}
      </Dialog>
    );
  }
  return (
    <aside className={cn("reader")} aria-busy="true" aria-label="Loading report">
      {body}
    </aside>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null),
    [checking, setChecking] = useState(true),
    [filters, setFilters] = useState(readFilters);
  const [debouncedQ, setDebouncedQ] = useState(() => readFilters().q);
  const [sources, setSources] = useState<Source[]>([]),
    [sourceSuggestions, setSourceSuggestions] = useState<
      { name: string; adapter_type: string; url: string }[]
    >([]),
    [stats, setStats] = useState<Stats>({
      total: 0,
      new_today: 0,
      saved: 0,
      failed_sources: 0,
      queued: 0,
    }),
    [briefings, setBriefings] = useState<Briefing[]>([]),
    [metaReady, setMetaReady] = useState(false),
    [metaRefreshing, setMetaRefreshing] = useState(false),
    [metaError, setMetaError] = useState(""),
    [ai, setAI] = useState<AI | null>(null),
    [storyConfig, setStoryConfig] = useState<StoryConfig | null>(null),
    [relations, setRelations] = useState<Relationship[]>([]);
  const [aiQueue, setAiQueue] = useState<AiQueue | null>(null);
  const [privateConfig, setPrivateConfig] = useState<PrivateConnection | null>(
    null,
  );
  const [items, setItems] = useState<FeedItem[]>([]),
    [total, setTotal] = useState(0),
    [next, setNext] = useState<string | null>(null),
    [loading, setLoading] = useState(false),
    [detail, setDetail] = useState<Detail | null>(null),
    [openingId, setOpeningId] = useState<string | null>(null);
  const readerBusy = openingId !== null && openingId !== detail?.id;
  const [collectionMembers, setCollectionMembers] = useState<
    {
      id: string;
      item_id: string | null;
      cve_id: string | null;
      note: string;
      title?: string;
      unavailable?: boolean;
    }[]
  >([]);
  const [collectionLoading, setCollectionLoading] = useState(false);
  const [collectionError, setCollectionError] = useState("");
  const [collectionCveLoading, setCollectionCveLoading] = useState(false);
  const [collectionCveRows, setCollectionCveRows] = useState<
    Record<string, CveRow>
  >({});
  const [settingsTab, setSettingsTab] = useState<SettingsTab>(readSettingsTab);
  const [error, setError] = useState(""),
    [doorNotice, setDoorNotice] = useState(""),
    [statusNotice, setStatusNotice] = useState(""),
    {
      items: notifications,
      push: pushNotification,
      dismiss: dismissNotification,
      clearAll: clearNotifications,
    } = useNotifications(),
    [modal, setModal] = useState(""),
    [editing, setEditing] = useState<Source | null>(null),
    [removing, setRemoving] = useState<Source | null>(null),
    [removingBriefing, setRemovingBriefing] = useState<Briefing | null>(null),
    [reconnect, setReconnect] = useState<Source | null>(null),
    [busy, setBusy] = useState(false),
    [sourceActionBusyId, setSourceActionBusyId] = useState<string | null>(
      null,
    ),
    [verifyingSourceIds, setVerifyingSourceIds] = useState(
      () => new Set<string>(),
    ),
    [sourceHistoryTick, setSourceHistoryTick] = useState(0),
    [cveCatalogSync, setCveCatalogSync] = useState<CveCatalogSync | null>(null),
    [briefingMode, setBriefingMode] = useState("auto"),
    [report, setReport] = useState<string | null>(
      new URLSearchParams(location.search).get("report"),
    );
  const [theme, setTheme] = useState<ThemeId>(() => {
      const stored = readPref(PREF_THEME);
      return isTheme(stored) ? stored : "dark";
    }),
    [columns, setColumns] = useState(
      Math.min(3, Math.max(1, Number(readPref(PREF_COLUMNS)) || 1)),
    ),
    [density, setDensity] = useState(
      localStorage.getItem("lantern-density") || "comfortable",
    ),
    [grouped, setGrouped] = useState(
      readPref(PREF_GROUP_STORIES) !== "false",
    ),
    [timezone, setTimezone] = useState(() => {
      const stored = localStorage.getItem("lantern-timezone");
      const fallback = Intl.DateTimeFormat().resolvedOptions().timeZone;
      const pick = stored || fallback;
      return isValidTimezone(pick) ? pick : fallback;
    }),
    [windowTimezone, setWindowTimezone] = useState(() => {
      const stored = localStorage.getItem("lantern-window-timezone");
      return stored && isValidTimezone(stored) ? stored : "UTC";
    });
  const sessionEpoch = useRef(0);
  const metaHasLoaded = useRef(false);
  const errorAlertRef = useRef<HTMLDivElement>(null);
  const accountMenu = useRef<HTMLDetailsElement>(null);
  const mobileNavMenu = useRef<HTMLDetailsElement>(null);
  const feedViewOptions = useRef<HTMLDetailsElement>(null);
  const search = useRef<HTMLInputElement>(null),
    opener = useRef<HTMLElement | null>(null),
    request = useRef(0),
    collectionRequest = useRef(0),
    detailRequest = useRef(0),
    verifySession = useRef(0),
    detailRef = useRef<Detail | null>(null),
    changeStateRef = useRef<
      (item: Pick<FeedItem, "id" | "saved" | "read">, key: "read" | "saved") => void
    >(() => undefined);
  const handleAuthFailure = useCallback(() => {
    sessionEpoch.current += 1;
    request.current += 1;
    metaHasLoaded.current = false;
    setMetaReady(false);
    setPrivateConfig(null);
    setRelations([]);
    setNext(null);
    setTotal(0);
    setLoading(false);
    detailRequest.current += 1;
    setUser(null);
    setDetail(null);
    setItems([]);
    setReport(null);
    setSources([]);
    setBriefings([]);
    setVerifyingSourceIds(new Set());
    verifySession.current += 1;
    setCollectionMembers([]);
    setCollectionLoading(false);
    setCollectionError("");
    setCollectionCveLoading(false);
    setCollectionCveRows({});
  }, []);
  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) {
        handleAuthFailure();
        setError("Session expired. Sign in again.");
        return;
      }
      setError(
        e instanceof Error ? e.message : "Could not complete the request.",
      );
    },
    [handleAuthFailure],
  );
  const { view } = filters;
  useEffect(() => {
    let gone = false;
    api<User>("/auth/me")
      .catch(async (error) => {
        if (!(error instanceof ApiError) || error.status !== 401) throw error;
        try {
          const opened = await api<{ user: User }>("/auth/local", {
            method: "POST",
          });
          return opened.user;
        } catch (localError) {
          if (localError instanceof ApiError && localError.status === 409) {
            throw new ApiError(
              "Local-only mode needs one administrator. Keep a single administrator, or delete .local/local-only and sign in.",
              409,
            );
          }
          return null;
        }
      })
      .then((user) => {
        if (!gone && user) setUser(user);
      })
      .catch((error) => {
        if (!gone && error instanceof ApiError) setDoorNotice(error.message);
      })
      .finally(() => {
        if (!gone) setChecking(false);
      });
    return () => {
      gone = true;
    };
  }, []);
  useEffect(() => {
    if (!user) {
      setAiQueue(null);
      return;
    }
    let gone = false;
    let timer = 0;
    let delay = 2000;
    const tick = () => {
      if (document.hidden) {
        timer = window.setTimeout(tick, 5000);
        return;
      }
      api<AiQueue>("/ai/queue")
        .then((queue) => {
          if (gone) return;
          setAiQueue(queue);
          const active = queue.yours.some(
            (job) => job.status === "running" || job.status === "queued",
          );
          delay = active ? 2000 : Math.min(Math.round(delay * 1.4), 30000);
          timer = window.setTimeout(tick, delay);
        })
        .catch(() => {
          if (!gone) timer = window.setTimeout(tick, 10000);
        });
    };
    const onVisible = () => {
      if (!document.hidden && !gone) {
        window.clearTimeout(timer);
        delay = 2000;
        tick();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    tick();
    return () => {
      gone = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [user]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    writePref(PREF_THEME, theme);
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", themes[theme].color);
  }, [theme]);
  const dialogOpen =
    Boolean(modal) ||
    Boolean(editing) ||
    Boolean(removing) ||
    Boolean(reconnect);
  useEffect(() => {
    if (error && !dialogOpen && errorAlertRef.current) {
      errorAlertRef.current.scrollIntoView({
        behavior: "smooth",
        block: "nearest",
      });
    }
  }, [error, dialogOpen]);
  useEffect(() => {
    writePref(PREF_COLUMNS, String(columns));
    writePref(PREF_GROUP_STORIES, String(grouped));
    localStorage.setItem("lantern-density", density);
    localStorage.setItem("lantern-timezone", timezone);
    localStorage.setItem("lantern-window-timezone", windowTimezone);
  }, [columns, grouped, density, timezone, windowTimezone]);
  const profileHydrated = useRef(false);
  const profileUser = useRef<string | null>(null);
  const profileMigrated = useRef(false);
  const [displayName, setDisplayName] = useState("");
  useEffect(() => {
    setDisplayName(user?.profile?.display_name || user?.username || "");
  }, [user?.id, user?.profile?.display_name, user?.username]);
  useEffect(() => {
    if (!user?.id || !user.profile) return;
    if (profileUser.current !== user.id) {
      profileUser.current = user.id;
      profileHydrated.current = false;
      profileMigrated.current = false;
    }
    const profile = user.profile;
    const same =
      theme === profile.theme &&
      timezone === profile.timezone &&
      windowTimezone ===
        (isValidTimezone(profile.window_timezone) ? profile.window_timezone : "UTC") &&
      density === profile.density &&
      columns === profile.columns &&
      grouped === profile.group_stories;
    if (!profileHydrated.current) {
      const claimed = localStorage.getItem("lantern-profile-claimed");
      const untouched =
        profile.timezone === "UTC" &&
        profile.theme === "dark" &&
        profile.density === "comfortable" &&
        profile.columns === 1 &&
        profile.group_stories;
      if (!profileMigrated.current && untouched && !claimed) {
        profileMigrated.current = true;
        localStorage.setItem("lantern-profile-claimed", user.id);
        const storedTheme = readPref(PREF_THEME);
        const storedZone = localStorage.getItem("lantern-timezone");
        const storedDensity = localStorage.getItem("lantern-density");
        const storedColumns = Number(readPref(PREF_COLUMNS));
        const storedGrouped = readPref(PREF_GROUP_STORIES);
        if (isTheme(storedTheme)) setTheme(storedTheme);
        if (storedZone && isValidTimezone(storedZone)) setTimezone(storedZone);
        if (storedDensity === "comfortable" || storedDensity === "compact")
          setDensity(storedDensity);
        if (storedColumns >= 1 && storedColumns <= 3) setColumns(storedColumns);
        if (storedGrouped === "true" || storedGrouped === "false")
          setGrouped(storedGrouped === "true");
        profileHydrated.current = true;
        return;
      }
      if (!same) {
        setTheme(profile.theme);
        setTimezone(isValidTimezone(profile.timezone) ? profile.timezone : "UTC");
        setWindowTimezone(
          isValidTimezone(profile.window_timezone) ? profile.window_timezone : "UTC",
        );
        setDensity(profile.density);
        setColumns(profile.columns);
        setGrouped(profile.group_stories);
        return;
      }
      profileHydrated.current = true;
      return;
    }
    if (same) return;
    const timer = window.setTimeout(() => {
      api<User>("/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({
          theme,
          timezone,
          window_timezone: windowTimezone,
          density,
          columns,
          group_stories: grouped,
        }),
      })
        .then(setUser)
        .catch(fail);
    }, 400);
    return () => window.clearTimeout(timer);
  }, [user, theme, timezone, windowTimezone, density, columns, grouped, fail]);
  useEffect(() => {
    const p = new URLSearchParams();
    const visible =
      filters.view === "overview" ? { ...filters, period: "today" } : filters;
    Object.entries(visible).forEach(([k, v]) => {
      if (v) p.set(k, String(v));
    });
    if (report) p.set("report", report);
    if (filters.view === "settings") {
      p.set("settings_tab", settingsTab);
    }
    history.replaceState(null, "", "?" + p);
  }, [filters, report, settingsTab]);
  useEffect(() => {
    const pop = () => {
      detailRequest.current += 1;
      setFilters(readFilters());
      setReport(new URLSearchParams(location.search).get("report"));
      setDetail(null);
      setSettingsTab(readSettingsTab());
    };
    addEventListener("popstate", pop);
    return () => removeEventListener("popstate", pop);
  }, []);
  useEffect(() => {
    const close = (event: Event) => {
      const menu = feedViewOptions.current;
      if (!menu?.open) return;
      const target = event.target;
      if (target instanceof Node && menu.contains(target)) return;
      menu.open = false;
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("touchstart", close, { passive: true });
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("touchstart", close);
    };
  }, []);
  function closeAccount() {
    if (accountMenu.current) accountMenu.current.open = false;
  }
  function closeFeedViewOptions() {
    if (feedViewOptions.current) feedViewOptions.current.open = false;
  }
  function go(view: View, patch: Partial<Filters> = {}) {
    closeAccount();
    closeFeedViewOptions();
    if (mobileNavMenu.current) {
      mobileNavMenu.current.open = false;
    }
    detailRequest.current += 1;
    history.pushState(null, "", location.href);
    setFilters({
      view,
      q: "",
      source: "",
      source_kind: "",
      unread: false,
      period: "all",
      attention: false,
      cve_period: "",
      cve_id: "",
      cve_sort: "",
      since_cutoff: "",
      since_as_of: "",
      collection: "",
      ...patch,
    });
    setDetail(null);
    setReport(null);
  }
  function openCve(cveId: string) {
    sessionStorage.setItem(CVE_CATALOG_SCROLL, String(window.scrollY));
    history.pushState(null, "", location.href);
    setFilters((current) => ({ ...current, view: "cve", cve_id: cveId }));
    setDetail(null);
    setReport(null);
  }
  function openSettings(tab: SettingsTab) {
    setSettingsTab(tab);
    go("settings");
  }
  function closeCveDetail() {
    history.pushState(null, "", location.href);
    setFilters((current) => ({ ...current, view: "cves", cve_id: "" }));
    requestAnimationFrame(() => {
      const y = Number(sessionStorage.getItem(CVE_CATALOG_SCROLL) || 0);
      window.scrollTo(0, y);
    });
  }
  const sinceBriefingAnchor = useMemo(() => {
    const day = (date: Date) =>
      new Intl.DateTimeFormat("en-CA", {
        timeZone: timezone,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
      }).format(date);
    const todayLocal = day(new Date());
    const todayBriefing = briefings.find(
      (b) =>
        ["daily_summary", "title_digest"].includes(b.body.kind) &&
        b.body.timezone === timezone &&
        day(new Date(b.window_start)) === todayLocal,
    );
    if (todayBriefing) {
      return `${todayBriefing.id}:${todayBriefing.created_at}`;
    }
    return briefings
      .slice(0, 3)
      .map((b) => `${b.id}:${b.created_at}`)
      .join("|");
  }, [briefings, timezone]);

  const refreshMeta = useCallback(async () => {
    const epoch = sessionEpoch.current;
    const hadData = metaHasLoaded.current;
    if (hadData) setMetaRefreshing(true);
    setMetaError("");
    const needsCore = [
      "overview",
      "feed",
      "saved",
      "sources",
      "briefings",
      "cves",
      "cve",
      "watchlists",
    ].includes(view);
    const needsAi = ["overview", "settings", "feed", "saved"].includes(view);
    const tasks: Promise<unknown>[] = [];
    const keys: string[] = [];
    if (needsCore) {
      tasks.push(api<Source[]>("/sources"));
      keys.push("sources");
      tasks.push(
        api<Stats>("/dashboard?timezone=" + encodeURIComponent(timezone)),
      );
      keys.push("dashboard");
      tasks.push(api<Briefing[]>("/briefings"));
      keys.push("briefings");
    }
    if (needsAi) {
      tasks.push(api<AI>("/ai/status"));
      keys.push("ai");
      tasks.push(api<StoryConfig>("/ai/story-config"));
      keys.push("story");
    }
    if (view === "sources" || view === "settings") {
      tasks.push(api<PrivateConnection>("/private-telegram"));
      keys.push("private");
    }
    if (view === "sources" || view === "cves" || view === "cve" || view === "overview") {
      tasks.push(api<CveCatalogSync>("/catalog/sync"));
      keys.push("catalog");
    }
    if (view === "sources" && user?.role === "admin") {
      tasks.push(
        api<{ name: string; adapter_type: string; url: string }[]>(
          "/sources/suggestions",
        ),
      );
      keys.push("suggestions");
    }
    if (!tasks.length) {
      setMetaRefreshing(false);
      return;
    }
    const results = await Promise.allSettled(tasks);
    if (epoch !== sessionEpoch.current) return;
    for (const result of results) {
      if (
        result.status === "rejected" &&
        result.reason instanceof ApiError &&
        result.reason.status === 401
      ) {
        handleAuthFailure();
        setError("Session expired. Sign in again.");
        return;
      }
    }
    const byKey = Object.fromEntries(
      keys.map((key, index) => [key, results[index]]),
    );
    if (byKey.sources?.status === "fulfilled")
      setSources(byKey.sources.value as Source[]);
    if (byKey.dashboard?.status === "fulfilled")
      setStats(byKey.dashboard.value as Stats);
    if (byKey.briefings?.status === "fulfilled")
      setBriefings(byKey.briefings.value as Briefing[]);
    if (byKey.ai?.status === "fulfilled") setAI(byKey.ai.value as AI);
    if (byKey.story?.status === "fulfilled")
      setStoryConfig(byKey.story.value as StoryConfig);
    if (byKey.private?.status === "fulfilled")
      setPrivateConfig(byKey.private.value as PrivateConnection);
    if (byKey.catalog?.status === "fulfilled")
      setCveCatalogSync(byKey.catalog.value as CveCatalogSync);
    if (byKey.suggestions?.status === "fulfilled")
      setSourceSuggestions(byKey.suggestions.value as typeof sourceSuggestions);
    const coreFailed = ["sources", "dashboard", "briefings"]
      .map((key) => byKey[key])
      .filter(Boolean)
      .some((r) => r!.status === "rejected");
    if (coreFailed && !hadData) {
      setMetaError("Could not refresh workspace data.");
    }
    metaHasLoaded.current = true;
    setMetaReady(true);
    setMetaRefreshing(false);
  }, [timezone, handleAuthFailure, view, user?.role]);
  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQ(filters.q), 300);
    return () => window.clearTimeout(t);
  }, [filters.q]);
  const loadFeed = useCallback(
    async (cursor?: string) => {
      const id = ++request.current;
      setLoading(true);
      const p = new URLSearchParams({
        q: debouncedQ,
        unread: String(filters.unread),
        saved: String(view === "saved"),
        period: view === "overview" ? "today" : filters.period,
        timezone,
        grouped: String(grouped),
        limit: view === "overview" ? "8" : "30",
      });
      if (filters.source) p.set("source", filters.source);
      if (filters.source_kind) p.set("source_kind", filters.source_kind);
      if (filters.since_cutoff) p.set("first_seen_after", filters.since_cutoff);
      if (filters.since_as_of) p.set("first_seen_before", filters.since_as_of);
      if (filters.since_cutoff || filters.since_as_of) p.set("period", "all");
      if (filters.collection) p.set("collection", filters.collection);
      if (cursor) p.set("cursor", cursor);
      try {
        const data = await api<{
          items: FeedItem[];
          next_cursor: string | null;
          total: number;
        }>("/items?" + p);
        if (id === request.current) {
          setItems((old) => (cursor ? [...old, ...data.items] : data.items));
          setNext(data.next_cursor);
          setTotal(data.total);
        }
      } catch (e) {
        if (id === request.current) fail(e);
      } finally {
        if (id === request.current) setLoading(false);
      }
    },
    [
      debouncedQ,
      filters.unread,
      filters.period,
      filters.source,
      filters.source_kind,
      filters.since_cutoff,
      filters.since_as_of,
      filters.collection,
      view,
      timezone,
      grouped,
      fail,
    ],
  );
  const refreshRelations = useCallback(async () => {
    const epoch = sessionEpoch.current;
    const result = await api<Relationship[]>("/relationships");
    if (epoch === sessionEpoch.current) setRelations(result);
  }, []);
  useEffect(() => {
    if (user) {
      refreshMeta().catch(fail);
      refreshRelations().catch(fail);
    }
  }, [user, refreshMeta, refreshRelations, fail]);
  useEffect(() => {
    if (!user || !["overview", "feed", "saved"].includes(view)) return;
    const t = setTimeout(() => {
      loadFeed();
    }, 200);
    return () => clearTimeout(t);
  }, [user, view, loadFeed, filters.collection]);
  useEffect(() => {
    if (!user || view !== "saved" || !filters.collection) {
      collectionRequest.current += 1;
      setCollectionMembers([]);
      setCollectionLoading(false);
      setCollectionError("");
      return;
    }
    const id = ++collectionRequest.current;
    setCollectionLoading(true);
    setCollectionError("");
    void api<typeof collectionMembers>(
      `/collections/${filters.collection}/items`,
    )
      .then((rows) => {
        if (id !== collectionRequest.current) return;
        setCollectionMembers(rows);
      })
      .catch((e) => {
        if (id !== collectionRequest.current) return;
        setCollectionMembers([]);
        setCollectionError("Could not load this collection.");
        fail(e);
      })
      .finally(() => {
        if (id === collectionRequest.current) setCollectionLoading(false);
      });
  }, [user, view, filters.collection, fail]);
  useEffect(() => {
    if (!user || view !== "saved" || !filters.collection) {
      setCollectionCveRows({});
      setCollectionCveLoading(false);
      return;
    }
    const ids = collectionMembers
      .map((member) => member.cve_id)
      .filter((value): value is string => Boolean(value));
    if (!ids.length) {
      setCollectionCveRows({});
      setCollectionCveLoading(false);
      return;
    }
    const fetchId = collectionRequest.current;
    setCollectionCveLoading(true);
    let gone = false;
    void Promise.all(
      ids.map(async (cveId) => {
        try {
          const row = await api<CveRow>("/cves/" + encodeURIComponent(cveId));
          return [cveId, row] as const;
        } catch {
          return null;
        }
      }),
    ).then((rows) => {
      if (gone || fetchId !== collectionRequest.current) return;
      const map: Record<string, CveRow> = {};
      for (const row of rows) {
        if (row) map[row[0]] = row[1];
      }
      setCollectionCveRows(map);
      setCollectionCveLoading(false);
    });
    return () => {
      gone = true;
    };
  }, [user, view, filters.collection, collectionMembers]);
  useEffect(() => {
    if (!user || !["overview", "feed", "saved"].includes(view)) return;
    const t = setInterval(() => {
      refreshMeta().catch(fail);
    }, 30000);
    return () => clearInterval(t);
  }, [user, refreshMeta, fail, view]);
  async function openItem(id: string, trigger?: HTMLElement) {
    const sequence = ++detailRequest.current;
    setOpeningId(id);
    if (!detail) opener.current = trigger ?? (document.activeElement as HTMLElement);
    try {
      const d = await api<Detail>("/items/" + id);
      if (sequence !== detailRequest.current) return;
      setDetail(d);
      setOpeningId((current) => (current === id ? null : current));
      await api("/items/" + id + "/state", {
        method: "PATCH",
        body: JSON.stringify({ read: true }),
      });
      setItems((old) =>
        old.map((p) => (p.id === id ? { ...p, read: true } : p)),
      );
      setDetail((old) => (old?.id === id ? { ...old, read: true } : old));
    } catch (e) {
      if (sequence === detailRequest.current) {
        setOpeningId((current) => (current === id ? null : current));
      }
      fail(e);
    }
  }
  const closeReader = useCallback(() => {
    ++detailRequest.current;
    setOpeningId(null);
    const identity = detailRef.current?.id;
    setDetail(null);
    const trigger = opener.current;
    opener.current = null;
    requestAnimationFrame(() => {
      const target = trigger?.isConnected
        ? trigger
        : identity && document.querySelector<HTMLElement>(
            `[data-report-id="${CSS.escape(identity)}"]`,
          );
      if (target) target.focus();
    });
  }, []);
  useEffect(() => {
    detailRef.current = readerBusy ? null : detail;
  }, [detail, readerBusy]);
  async function changeState(
    item: Pick<FeedItem, "id" | "saved" | "read">,
    key: "read" | "saved",
  ) {
    const epoch = sessionEpoch.current;
    try {
      await api("/items/" + item.id + "/state", {
        method: "PATCH",
        body: JSON.stringify({ [key]: !item[key] }),
      });
      if (epoch !== sessionEpoch.current) return;
      const next = !item[key];
      setItems((old) => {
        const mapped = old.map((p) =>
          p.id === item.id ? { ...p, [key]: next } : p,
        );
        if (view === "saved" && key === "saved" && !next) {
          return mapped.filter((p) => p.id !== item.id);
        }
        if (filters.unread && key === "read" && next) {
          return mapped.filter((p) => p.id !== item.id);
        }
        return mapped;
      });
      setTotal((count) =>
        (view === "saved" && key === "saved" && !next) ||
        (filters.unread && key === "read" && next)
          ? Math.max(0, count - 1)
          : count,
      );
      setDetail((old) =>
        old?.id === item.id ? { ...old, [key]: next } : old,
      );
      refreshMeta().catch(fail);
    } catch (e) {
      fail(e);
    }
  }
  changeStateRef.current = changeState;
  function collectionMemberMatches(member: (typeof collectionMembers)[number]) {
    const q = filters.q.trim().toLowerCase();
    if (!q) return true;
    if (member.cve_id?.toLowerCase().includes(q)) return true;
    return (member.title || "").toLowerCase().includes(q);
  }
  function renderFeedItem(item: FeedItem, memberNote?: string) {
    return (
      <article
        key={item.id}
        className={cn(
          "feed-card " +
            (item.read ? "is-read" : "") +
            (detail?.id === item.id ? " selected" : ""),
        )}
      >
        <div className={cn("feed-meta")}>
          {!item.read && (
            <span
              className={cn("unread-dot")}
              title="Unread"
              aria-hidden="true"
            />
          )}
          <SourceOrigins
            sources={item.sources}
            privatePost={item.visibility === "private"}
          />
        </div>
        <button
          className={cn("feed-open")}
          data-report-id={item.id}
          onClick={(event) => openItem(item.id, event.currentTarget)}
        >
          <h3>
            <Bidi text={item.title} block />
          </h3>
          {density === "comfortable" &&
            excerptAdds(item.excerpt, item.title) && (
              <Bidi text={item.excerpt} className={"excerpt"} block />
            )}
        </button>
        <div className={cn("feed-card-bottom")}>
          <small>
            {item.published_at
              ? "Published " + displayTime(item.published_at, timezone)
              : "Publication date unavailable"}
          </small>
          <button
            className={cn("icon-button")}
            aria-label={item.saved ? "Unsave item" : "Save item"}
            aria-pressed={item.saved}
            onClick={() => changeState(item, "saved")}
          >
            <Icon name="saved" />
          </button>
        </div>
        {memberNote ? (
          <p className="mb-0 text-sm text-muted">{memberNote}</p>
        ) : null}
        {(item.story_size || 1) > 1 && (
          <button
            className={cn("story-count")}
            onClick={(event) => openItem(item.id, event.currentTarget)}
          >
            {item.story_size} reports · {item.story_source_count} sources ·
            Latest publication{" "}
            {displayTime(
              item.story_updated_at || item.published_at || "",
              timezone,
            )}
          </button>
        )}
      </article>
    );
  }
  const visibleCollectionMembers =
    view === "saved" && filters.collection
      ? collectionMembers.filter(collectionMemberMatches)
      : [];
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (
        (e.target as HTMLElement).closest(
          "input,textarea,select,[contenteditable=true]",
        ) ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey
      )
        return;
      if (document.querySelector("dialog[open]")) return;
      if (e.key === "/") {
        e.preventDefault();
        search.current?.focus();
      }
      if (e.key === "?") setModal("help");
      if (e.key === "Escape") closeReader();
      const focused = detailRef.current;
      if (focused && ["s", "r"].includes(e.key)) {
        e.preventDefault();
        void changeStateRef.current(focused, e.key === "s" ? "saved" : "read");
      }
      if (["j", "k"].includes(e.key)) {
        e.preventDefault();
        const rows = Array.from(
          document.querySelectorAll<HTMLButtonElement>(".feed-open"),
        );
        const i = rows.indexOf(document.activeElement as HTMLButtonElement);
        rows[
          Math.max(0, Math.min(rows.length - 1, i + (e.key === "j" ? 1 : -1)))
        ]?.focus();
      }
    };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, []);
  async function verifyAll(sourceIds: string[] = [], label = "all enabled sources") {
    const session = sessionEpoch.current;
    const run = ++verifySession.current;
    setBusy(true);
    setStatusNotice(`Verifying ${label}…`);
    try {
      const batch = await api<{
        queued: number;
        jobs: { id: string; source_id: string }[];
      }>("/sources/verify", {
        method: "POST",
        body: JSON.stringify({ source_ids: sourceIds }),
      });
      if (run !== verifySession.current || session !== sessionEpoch.current) return;
      const jobToSource = new Map(
        batch.jobs.map((job) => [job.id, job.source_id]),
      );
      setVerifyingSourceIds((prev) => {
        const next = new Set(prev);
        for (const job of batch.jobs) next.add(job.source_id);
        return next;
      });
      const pending = new Set(batch.jobs.map((job) => job.id));
      for (let i = 0; i < 90 && pending.size; i++) {
        if (run !== verifySession.current || session !== sessionEpoch.current) break;
        await new Promise((r) => setTimeout(r, 2000));
        if (run !== verifySession.current || session !== sessionEpoch.current) break;
        await refreshMeta();
        const settled = await Promise.all(
          [...pending].map(async (id) => {
            const job = await api<Job>("/jobs/" + id);
            return ["succeeded", "failed", "cancelled"].includes(job.status)
              ? id
              : null;
          }),
        );
        for (const id of settled) {
          if (!id) continue;
          pending.delete(id);
          const sourceId = jobToSource.get(id);
          if (sourceId) {
            setVerifyingSourceIds((prev) => {
              const next = new Set(prev);
              next.delete(sourceId);
              return next;
            });
          }
        }
        if (run !== verifySession.current) break;
        if (pending.size) {
          setStatusNotice(
            `Verification in progress… ${pending.size} of ${batch.queued} still running.`,
          );
        } else {
          setStatusNotice("");
          pushNotification(`Verification finished for ${batch.queued} source(s).`);
        }
        if (!pending.size) break;
      }
      if (run !== verifySession.current && pending.size) {
        setVerifyingSourceIds((prev) => {
          const next = new Set(prev);
          for (const jobId of pending) {
            const sourceId = jobToSource.get(jobId);
            if (sourceId) next.delete(sourceId);
          }
          return next;
        });
      } else if (
        run === verifySession.current &&
        session === sessionEpoch.current &&
        pending.size
      ) {
        setVerifyingSourceIds((prev) => {
          const next = new Set(prev);
          for (const jobId of pending) {
            const sourceId = jobToSource.get(jobId);
            if (sourceId) next.delete(sourceId);
          }
          return next;
        });
        setStatusNotice("");
        pushNotification(
          `${pending.size} verification job(s) still pending after 3 minutes. Check source badges later.`,
        );
      }
    } catch (e) {
      if (run === verifySession.current) fail(e);
    } finally {
      if (run === verifySession.current) {
        setBusy(false);
        setStatusNotice("");
      }
    }
  }

  async function sourceAction(s: Source, action: string) {
    setSourceActionBusyId(s.id);
    if (action === "verify") {
      setVerifyingSourceIds((prev) => new Set(prev).add(s.id));
    }
    setStatusNotice(
      action === "refresh"
        ? "Refreshing " + s.name + "…"
        : action === "verify"
          ? "Verifying " + s.name + "…"
          : "Updating source…",
    );
    try {
      if (action === "refresh" || action === "reconnect") {
        await waitForJob(
          await api<Job>("/sources/" + s.id + "/" + action, { method: "POST" }),
          setStatusNotice,
        );
        setStatusNotice("");
        pushNotification("Source refreshed.");
        setReconnect(null);
      } else if (action === "verify") {
        const result = await waitForJob(
          await api<Job>("/sources/" + s.id + "/verify", { method: "POST" }),
          setStatusNotice,
          Object.fromEntries(
            [
              "rsshub_unreachable",
              "rsshub_setup_required",
              "rsshub_timeout",
              "x_auth_required",
              "dependency_unavailable",
            ].map((c) => [c, sourceErrorMessage(c)]),
          ),
        );
        const count = result.result?.sample_count;
        setStatusNotice("");
        pushNotification(
          count != null
            ? `${s.name} is reachable (${count} entries in feed sample).`
            : `${s.name} is reachable.`,
        );
      } else {
        await api("/sources/" + s.id, {
          method: "PATCH",
          body: JSON.stringify({
            config_version: s.config_version,
            enabled: !s.enabled,
          }),
        });
        setStatusNotice("");
        pushNotification(s.enabled ? "Source paused." : "Source resumed.");
      }
      await refreshMeta();
      if (action === "refresh" || action === "verify") {
        setSourceHistoryTick((n) => n + 1);
      }
    } catch (e) {
      fail(e);
    } finally {
      setStatusNotice("");
      if (action === "verify") {
        setVerifyingSourceIds((prev) => {
          const next = new Set(prev);
          next.delete(s.id);
          return next;
        });
      }
      setSourceActionBusyId(null);
    }
  }

  async function refreshKevCatalog() {
    setSourceActionBusyId(KEV_BUSY_ID);
    setStatusNotice("Refreshing CISA KEV catalog…");
    try {
      await waitForJob(
        await api<Job>("/catalog/kev/refresh", { method: "POST" }),
        setStatusNotice,
      );
      setStatusNotice("");
      pushNotification("CISA KEV catalog refreshed.");
      await refreshMeta();
    } catch (e) {
      fail(e);
    } finally {
      setSourceActionBusyId(null);
    }
  }

  if (checking) return <div className={cn("boot")}>Connecting to Lantern…</div>;
  if (!user)
    return (
      <Login
        notice={doorNotice}
        onLogin={() => api<User>("/auth/me").then(setUser)}
      />
    );
  const title =
    view === "cve"
      ? filters.cve_id || "CVE detail"
      : navigation.find((n) => n[0] === view)?.[1],
    selected = briefings.find((b) => b.id === report),
    sinceWindowActive =
      view === "feed" && Boolean(filters.since_cutoff && filters.since_as_of);
  const briefingDateMax = new Intl.DateTimeFormat("en-CA", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  const sourceList = sources.filter(
    (s) =>
      !filters.attention ||
      (s.enabled && s.health !== "healthy" && s.health !== "unverified"),
  );
  const cveCatalogAll = sources.filter((s) => s.adapter_type === "nvd");
  const cveCatalogSources = sourceList.filter((s) => s.adapter_type === "nvd");
  const kevCatalogRow = cveCatalogSyncSources(cveCatalogSync).find(
    (row) => row.id === "kev",
  );
  const kevCatalogDisplay =
    kevCatalogRow &&
    (!filters.attention ||
      (kevCatalogRow.health !== "healthy" &&
        kevCatalogRow.health !== "unverified"))
      ? kevCatalogRow
      : null;
  const cveCatalogAttention = [
    ...cveCatalogAll,
    ...(kevCatalogRow
      ? [catalogSyncAsSource(kevCatalogRow, CISA_KEV_FEED_URL)]
      : []),
  ];
  const cveCatalogAttentionFiltered = sourceList.filter(
    (s) => s.adapter_type === "nvd",
  );
  const cveCatalogAttentionList = filters.attention
    ? [
        ...cveCatalogAttentionFiltered,
        ...(kevCatalogRow &&
        kevCatalogRow.health !== "healthy" &&
        kevCatalogRow.health !== "unverified"
          ? [catalogSyncAsSource(kevCatalogRow, CISA_KEV_FEED_URL)]
          : []),
      ]
    : cveCatalogAttention;
  const jobsActivity =
    (aiQueue?.yours.length ?? 0) > 0 || stats.queued > 0;
  const openJobs = () => setModal("jobs");
  const openNotifications = () => setModal("notifications");
  const workspaceTools = (extra: string) => (
    <div className={cn("topbar-right") + " " + extra}>
      <button
        type="button"
        className={cn(
          "ai-indicator text-button quiet max-w-48 min-w-0 truncate sm:max-w-none",
        )}
        aria-label={
          jobsActivity
            ? "Background jobs — work in progress"
            : "Background jobs"
        }
        onClick={openJobs}
      >
        <span
          className={cn("status-dot " + (jobsActivity ? "" : "muted"))}
        />
        <span className="hidden sm:inline">Jobs</span>
      </button>
      <button
        type="button"
        className={cn(
          "ai-indicator text-button quiet max-w-48 min-w-0 truncate sm:max-w-none",
        )}
        aria-label={
          notifications.length
            ? `Notifications — ${notifications.length} recent`
            : "Notifications"
        }
        onClick={openNotifications}
      >
        <span
          className={cn(
            "status-dot " + (notifications.length ? "" : "muted"),
          )}
        />
        <span className="hidden sm:inline">Notifications</span>
      </button>
      <button
        className={cn(
          "ai-indicator text-button quiet max-w-48 min-w-0 truncate sm:max-w-none",
        )}
        aria-label={
          !ai?.enabled
            ? "Local AI settings — AI off"
            : ai.connection === "available"
              ? "Local AI settings — local AI reachable"
              : "Local AI settings — configured but unavailable"
        }
        onClick={() => openSettings("ai")}
      >
        <span
          className={cn(
            "status-dot " + (ai?.connection === "available" ? "" : "muted"),
          )}
        />
        <span className="hidden sm:inline">
          {!ai?.enabled
            ? "AI off"
            : ai.connection === "available"
              ? "Local AI reachable"
              : "AI configured · unavailable"}
        </span>
      </button>
      <button
        className={cn("icon-button")}
        aria-label={"Use " + themes[themes[theme].pair].label}
        onClick={() => setTheme(themes[theme].pair)}
      >
        <Icon name={themes[theme].mode === "dark" ? "sun" : "moon"} />
      </button>
      <button
        className={cn("icon-button")}
        aria-label="Keyboard shortcuts"
        onClick={() => setModal("help")}
      >
        ?
      </button>
    </div>
  );
  return (
    <div className={cn("app-shell")}>
      <a href="#main" className={cn("skip-link")}>
        Skip to content
      </a>
      <aside className={cn("sidebar")}>
        <a
          className={cn("brand") + " max-md:me-auto"}
          href="?view=overview"
          onClick={(e) => {
            e.preventDefault();
            go("overview");
          }}
        >
          <LanternMark />
          <span>Lantern</span>
        </a>
        {workspaceTools("order-2 shrink-0 md:hidden")}
        <nav
          aria-label="Main navigation"
          className="order-4 flex w-full min-w-0 items-center gap-1 pb-1 md:order-none md:grid md:w-auto md:overflow-visible"
        >
          {navigation
            .filter(
              ([id]) =>
                id !== "people" || (user.role === "admin" && !user.local_only),
            )
            .map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={
                  cn("nav-item " + (view === id ? "active" : "")) +
                  (!MOBILE_PRIMARY.has(id) ? " hidden md:inline-flex" : "")
                }
                aria-label={navAccessibleName(id, label, stats)}
                aria-current={view === id ? "page" : undefined}
                onClick={() => go(id)}
              >
                <Icon name={id} />
                <span className="md:hidden">{mobileNavLabel(id, label)}</span>
                <span className="hidden md:inline">{label}</span>
                {id === "saved" && stats.saved > 0 && (
                  <small>{stats.saved}</small>
                )}
                {id === "sources" && stats.failed_sources > 0 && (
                  <small className={cn("failure")}>{stats.failed_sources}</small>
                )}
              </button>
            ))}
          <details ref={mobileNavMenu} className="shrink-0 md:hidden">
            <summary
              className={cn(
                "nav-item " +
                  (!MOBILE_PRIMARY.has(view) || view === "cve" ? "active" : ""),
              )}
              aria-current={
                !MOBILE_PRIMARY.has(view) || view === "cve" ? "page" : undefined
              }
            >
              More
            </summary>
            <div className="grid gap-1 py-1">
              {navigation
                .filter(
                  ([id]) =>
                    (id !== "people" ||
                      (user.role === "admin" && !user.local_only)) &&
                    !MOBILE_PRIMARY.has(id),
                )
                .map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    className={cn("nav-item " + (view === id ? "active" : ""))}
                    aria-label={navAccessibleName(id, label, stats)}
                    aria-current={view === id ? "page" : undefined}
                    onClick={() => go(id)}
                  >
                    {label}
                  </button>
                ))}
            </div>
          </details>
        </nav>
        <div className={cn("sidebar-bottom") + " order-3 max-md:mt-0"}>
          <details className={cn("account-menu")} ref={accountMenu}>
            <summary>
              <Icon name="user" />
              <Bidi text={user.profile?.display_name || user.username} />
              <Icon name="chevron" />
            </summary>
            <div>
              <small>{user.local_only ? "Local workspace" : user.role}</small>
              <button
                className={cn("text-button")}
                onClick={() => {
                  closeAccount();
                  go("settings");
                }}
              >
                Workspace settings
              </button>
              {!user.local_only && (
              <button
                className={cn("text-button quiet")}
                onClick={async () => {
                  try {
                    await api("/auth/logout", { method: "POST" });
                    ++sessionEpoch.current;
                    ++request.current;
                    ++detailRequest.current;
                    setUser(null);
                    setItems([]);
                    setDetail(null);
                    setPrivateConfig(null);
                    setBriefings([]);
                    setRelations([]);
                    setStats({
                      total: 0,
                      new_today: 0,
                      saved: 0,
                      failed_sources: 0,
                      queued: 0,
                    });
                  } catch (e) {
                    fail(e);
                  }
                }}
              >
                Sign out
              </button>
              )}
            </div>
          </details>
        </div>
      </aside>
      <main id="main" className="min-w-0 md:ms-48">
        <div
          className={
            "mx-auto w-full px-4 md:px-8 " +
            (view === "settings" || view === "people" ? "max-w-3xl" : "max-w-[86rem]")
          }
        >
        {view !== "cve" && (
        <div className={cn("page-heading")}>
          <div className="min-w-0 flex-1">
            <h1>{view === "overview" ? "Today at a glance" : title}</h1>
            <p>
              {view === "overview"
                ? "Published since midnight · " + timezone
                : view === "feed"
                  ? sinceWindowActive
                    ? `Collection time: after ${displayTime(filters.since_cutoff, timezone)} through ${displayTime(filters.since_as_of, timezone)}.`
                    : "Search and read your collected reports."
                  : view === "cves"
                    ? "Official NVD catalog with severity and news mentions."
                  : view === "briefings"
                    ? "Public reports for a publication window, with original links."
                    : view === "sources"
                      ? "Manage collection and resolve source issues."
                      : view === "people"
                        ? "Accounts and the profile that belongs to each person."
                      : view === "saved"
                        ? "Reports you want to return to."
                      : view === "watchlists"
                        ? "CVE rules and your private match inbox."
                      : view === "settings"
                        ? "Your reading environment and local models."
                      : ""}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2">
            {workspaceTools("hidden md:flex")}
            {view === "sources" && user.role === "admin" && (
              <button
                className={cn("button")}
                onClick={() => {
                  setError("");
                  setModal("source");
                }}
              >
                <Icon name="plus" />
                Add source
              </button>
            )}
            {view === "briefings" && (
            <div className={cn("row-actions")}>
              <button
                className={cn("button secondary")}
                onClick={() => setModal("schedules")}
              >
                Manage schedules
              </button>
              <button
                className={cn("button")}
                onClick={() => {
                  setError("");
                  setStatusNotice("");
                  setModal("briefing");
                }}
              >
                <Icon name="plus" />
                Create briefing
              </button>
            </div>
            )}
          </div>
        </div>
        )}
        {metaRefreshing && (
          <p className="pb-2 text-xs text-muted" role="status" aria-live="polite">
            Updating…
          </p>
        )}
        {aiQueue && aiQueue.yours.length > 0 && (
          <button
            type="button"
            className={cn(
              "text-button quiet mb-2 block w-full text-start text-sm text-muted",
            )}
            onClick={openJobs}
          >
            {aiQueue.yours.map((job) => (
              <span
                key={job.id}
                role="status"
                aria-live="polite"
                className="my-0 block leading-5"
              >
                {aiQueueStatus(job, aiQueue.depth)}
              </span>
            ))}
          </button>
        )}
        <div className={cn("page-sections")}>
        {error && !dialogOpen && (
          <div
            ref={errorAlertRef}
            role="alert"
            className={cn("alert error")}
          >
            {error}
            <button
              className={cn("icon-button")}
              aria-label="Dismiss error"
              onClick={() => setError("")}
            >
              <Icon name="close" />
            </button>
          </div>
        )}
        {statusNotice && (
          <p className="text-sm text-muted" role="status" aria-live="polite">
            {statusNotice}
          </p>
        )}
        {metaError && (
          <p className={cn("failure text-sm")} role="alert">
            {metaError}{" "}
            <button
              type="button"
              className={cn("text-button")}
              onClick={() => void refreshMeta()}
            >
              Retry
            </button>
          </p>
        )}
        {view === "overview" && (
          <div className={cn("section-group")}>
            <SinceBriefing
              timezone={timezone}
              briefingAnchor={sinceBriefingAnchor}
              onOpenItem={openItem}
              onOpenCve={openCve}
              onBrowseAll={(cutoff, asOf) =>
                go("feed", {
                  period: "all",
                  q: "",
                  unread: false,
                  attention: false,
                  since_cutoff: utcQueryInstant(cutoff),
                  since_as_of: utcQueryInstant(asOf),
                })
              }
            />
            <section className={cn("stats")} aria-label="Workspace statistics">
              {[
                ["Published today", stats.new_today, "feed"],
                ["All reports", stats.total, "feed"],
                ["Saved for later", stats.saved, "saved"],
                ["Sources need attention", stats.failed_sources, "sources"],
              ].map(([label, count, target], i) => (
                <button
                  className={cn(
                    "stat" +
                      (i === 3 && Number(count) > 0 ? " attention" : ""),
                  )}
                  key={label}
                  onClick={() =>
                    go(
                      target as View,
                      i === 0
                        ? { period: "today" }
                        : i === 3
                          ? { attention: true }
                          : {},
                    )
                  }
                >
                  <span>{label}</span>
                  <strong>{Number(count).toLocaleString()}</strong>
                </button>
              ))}
            </section>
            <p className={cn("collection-status subtle")}>
              <span
                className={cn(
                  "status-dot " + (stats.failed_sources > 0 ? "muted" : ""),
                )}
              />{" "}
              {sources.filter((s) => s.enabled).length} active sources ·{" "}
              {stats.queued === 0
                ? "No jobs pending"
                : `${stats.queued.toLocaleString()} ${stats.queued === 1 ? "job" : "jobs"} pending`}{" "}
              <button className={cn("text-button")} onClick={openJobs}>
                View jobs
              </button>{" "}
              <button
                className={cn("text-button")}
                onClick={() => go("sources")}
              >
                Manage sources
              </button>
            </p>
            <DailySummary
              briefings={briefings}
              enabled={Boolean(ai?.enabled)}
              timezone={timezone}
              onChanged={refreshMeta}
              onError={fail}
              aiQueue={aiQueue}
              onOpenJobs={openJobs}
            />
          </div>
        )}
        {view === "cve" && filters.cve_id && (
          <CveDetailPage
            cveId={filters.cve_id}
            timezone={timezone}
            onBack={closeCveDetail}
            onOpenReport={openItem}
            onError={fail}
          />
        )}
        {view === "watchlists" && (
          <Watchlists
            onOpenCve={openCve}
            onOpenReport={openItem}
            onError={fail}
            initialCveRule={filters.cve_id || ""}
          />
        )}
        {view === "cves" && (
          <section
            className={cn(
              "intelligence " + (detail || readerBusy ? "has-reader" : ""),
            )}
          >
            <Cves
              timezone={timezone}
              initialPeriod={filters.cve_period || undefined}
              initialSort={filters.cve_sort || undefined}
              onOpenCve={openCve}
              onOpenReport={openItem}
              onError={fail}
            />
            {readerBusy ? (
              <ReaderLoading onClose={closeReader} />
            ) : detail && (
              <Reader
                key={detail.id}
                detail={detail}
                posts={[]}
                timezone={timezone}
                relations={relations}
                enabled={Boolean(ai?.enabled)}
                onClose={closeReader}
                onOpen={openItem}
                onChanged={async () => {
                  const openId = detail.id;
                  const data = await api<Detail>("/items/" + openId);
                  setDetail((current) =>
                    current?.id === openId ? data : current,
                  );
                  await refreshMeta();
                }}
                onRelations={async () => {
                  await refreshRelations();
                }}
                onError={fail}
                onState={(key) => changeState(detail, key)}
                aiQueue={aiQueue}
                onOpenJobs={openJobs}
              />
            )}
          </section>
        )}
        {["overview", "feed", "saved"].includes(view) && (
          <section
            className={cn(
              "intelligence " + (detail || readerBusy ? "has-reader" : ""),
            )}
          >
            <div className={cn("feed-panel")}>
              {view === "overview" && (
                <div className={cn("section-heading")}>
                  <h2>Today’s intelligence</h2>
                </div>
              )}
              <PlatformFilters
                value={filters.source_kind}
                showOther={sources.some(
                  (s) =>
                    s.adapter_type !== "nvd" &&
                    sourcePlatformKind(s.adapter_type) === "other",
                )}
                onChange={(source_kind) =>
                  setFilters({ ...filters, source_kind, source: "" })
                }
              />
              <div className={cn("feed-toolbar")}>
                <label className={cn("search-box")}>
                  <Icon name="search" />
                  <input
                    ref={search}
                    aria-label="Search intelligence"
                    placeholder="Search reports…"
                    value={filters.q}
                    onChange={(e) =>
                      setFilters({ ...filters, q: e.target.value })
                    }
                  />
                </label>
                {view !== "overview" && sinceWindowActive && (
                  <div className="flex basis-full flex-wrap items-center gap-2 text-sm text-muted">
                    <span>
                      Collected after {displayTime(filters.since_cutoff, timezone)} through{" "}
                      {displayTime(filters.since_as_of, timezone)}
                    </span>
                    <button
                      type="button"
                      className={cn("text-button")}
                      onClick={() =>
                        setFilters({
                          ...filters,
                          period: "all",
                          since_cutoff: "",
                          since_as_of: "",
                        })
                      }
                    >
                      Clear collection-time filter
                    </button>
                  </div>
                )}
                {view !== "overview" && !sinceWindowActive && (
                  <select
                    aria-label="Publication period"
                    value={filters.period}
                    onChange={(e) =>
                      setFilters({ ...filters, period: e.target.value })
                    }
                  >
                    <option value="today">Today</option>
                    <option value="24h">Last 24 hours</option>
                    <option value="7d">Last 7 days</option>
                    <option value="all">All time</option>
                  </select>
                )}
                <select
                  aria-label="Filter by source"
                  value={sourceFilterSelectValue(filters)}
                  onChange={(e) => {
                    const value = e.target.value;
                    if (value.startsWith(SOURCE_KIND_PREFIX)) {
                      setFilters({
                        ...filters,
                        source_kind: value.slice(SOURCE_KIND_PREFIX.length),
                        source: "",
                      });
                      return;
                    }
                    setFilters({
                      ...filters,
                      source: value,
                      source_kind: "",
                    });
                  }}
                >
                  <option value="">All sources</option>
                  {platforms
                    .filter(([kind]) => kind !== "other")
                    .map(([kind, label]) => (
                      <option
                        key={"all-" + kind}
                        value={SOURCE_KIND_PREFIX + kind}
                      >
                        All {label}
                      </option>
                    ))}
                  {platforms.map(([kind, label]) => {
                    const groupSources = sources.filter(
                      (s) =>
                        s.adapter_type !== "nvd" &&
                        sourcePlatformKind(s.adapter_type) === kind,
                    );
                    const privateChannels =
                      kind === "telegram"
                        ? (privateConfig?.allowed_channels ?? [])
                        : [];
                    if (!groupSources.length && !privateChannels.length) {
                      return null;
                    }
                    return (
                      <optgroup key={kind} label={label}>
                        {groupSources.map((s) => (
                          <option key={s.id} value={s.id} dir="auto">
                            {s.name}
                          </option>
                        ))}
                        {privateChannels.map((channel) => (
                          <option
                            key={"private:" + channel.id}
                            value={"private:" + channel.id}
                            dir="auto"
                          >
                            {channel.name} · Private
                          </option>
                        ))}
                      </optgroup>
                    );
                  })}
                </select>
                {view === "saved" && (
                  <SavedCollectionControl
                    value={filters.collection}
                    onChange={(collection) =>
                      setFilters({ ...filters, collection })
                    }
                    onError={fail}
                  />
                )}

                <label className={cn("check")}>
                  <input
                    type="checkbox"
                    checked={filters.unread}
                    onChange={(e) =>
                      setFilters({ ...filters, unread: e.target.checked })
                    }
                  />
                  Unread
                </label>
                <details ref={feedViewOptions} className={cn("feed-view-options text-sm")}>
                  <summary className={cn("button secondary cursor-pointer")}>
                    View options
                  </summary>
                  <div
                    className={cn("feed-view-options-panel")}
                    role="group"
                    aria-label="View options"
                  >
                    <label className="grid gap-1 text-[13px]">
                      <span className="text-muted">Stories</span>
                      <select
                        aria-label="Story grouping"
                        value={grouped ? "grouped" : "separate"}
                        onChange={(e) =>
                          setGrouped(e.target.value === "grouped")
                        }
                      >
                        <option value="separate">Separate cards</option>
                        <option value="grouped">Group stories</option>
                      </select>
                    </label>
                    {!detail && (
                      <label className="grid gap-1 text-[13px]">
                        <span className="text-muted">Columns</span>
                        <select
                          aria-label="Stream columns"
                          value={columns}
                          onChange={(e) => setColumns(Number(e.target.value))}
                        >
                          {[1, 2, 3].map((n) => (
                            <option key={n} value={n}>
                              {n} {n === 1 ? "column" : "columns"}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                    <label className="grid gap-1 text-[13px]">
                      <span className="text-muted">Density</span>
                      <select
                        aria-label="Reading density"
                        value={density}
                        onChange={(e) => setDensity(e.target.value)}
                      >
                        <option value="comfortable">Comfortable</option>
                        <option value="compact">Compact</option>
                      </select>
                    </label>
                  </div>
                </details>
                <button
                  className={cn("icon-button")}
                  aria-label="Refresh stream"
                  onClick={() => {
                    if (filters.collection && view === "saved") {
                      const id = ++collectionRequest.current;
                      setCollectionLoading(true);
                      setCollectionError("");
                      void api<typeof collectionMembers>(
                        `/collections/${filters.collection}/items`,
                      )
                        .then((rows) => {
                          if (id !== collectionRequest.current) return;
                          setCollectionMembers(rows);
                        })
                        .catch((e) => {
                          if (id !== collectionRequest.current) return;
                          setCollectionMembers([]);
                          setCollectionError("Could not load this collection.");
                          fail(e);
                        })
                        .finally(() => {
                          if (id === collectionRequest.current)
                            setCollectionLoading(false);
                        });
                    }
                    void loadFeed();
                  }}
                >
                  <Icon name="refresh" />
                </button>
                <small className="basis-full sm:ms-auto sm:basis-auto">
                  {view === "saved" && filters.collection && collectionLoading
                    ? "Loading collection…"
                    : loading
                      ? "Loading reports…"
                      : view === "saved" && filters.collection
                        ? visibleCollectionMembers.length + " collection items"
                        : items.length + " shown · " + total + " reports"}
                  {grouped ? " · grouped" : ""}
                </small>
                {view !== "overview" && feedFiltersActive(filters, sinceWindowActive) && (
                  <div
                    className="flex basis-full flex-wrap gap-2"
                    aria-label="Active filters"
                  >
                    {filters.q && (
                      <button
                        type="button"
                        className={cn("filter-chip")}
                        onClick={() => setFilters({ ...filters, q: "" })}
                      >
                        Search: {filters.q} ×
                      </button>
                    )}
                    {filters.period !== "all" && !sinceWindowActive && (
                      <button
                        type="button"
                        className={cn("filter-chip")}
                        onClick={() => setFilters({ ...filters, period: "all" })}
                      >
                        Period: {filters.period} ×
                      </button>
                    )}
                    {filters.unread && (
                      <button
                        type="button"
                        className={cn("filter-chip")}
                        onClick={() => setFilters({ ...filters, unread: false })}
                      >
                        Unread ×
                      </button>
                    )}
                    {(filters.source || filters.source_kind) && (
                      <button
                        type="button"
                        className={cn("filter-chip")}
                        onClick={() =>
                          setFilters({
                            ...filters,
                            source: "",
                            source_kind: "",
                          })
                        }
                      >
                        Source filter ×
                      </button>
                    )}
                    {sinceWindowActive && (
                      <button
                        type="button"
                        className={cn("filter-chip")}
                        onClick={() =>
                          setFilters({
                            ...filters,
                            since_cutoff: "",
                            since_as_of: "",
                          })
                        }
                      >
                        Collection-time window ×
                      </button>
                    )}
                    {filters.collection && view === "saved" && (
                      <button
                        type="button"
                        className={cn("filter-chip")}
                        onClick={() => setFilters({ ...filters, collection: "" })}
                      >
                        Collection ×
                      </button>
                    )}
                  </div>
                )}
              </div>
              <div
                className={cn(
                  "feed-list columns-" +
                    columns +
                    " density-" +
                    density +
                    (loading && items.length ? " feed-list-busy" : ""),
                )}
                aria-busy={
                  loading ||
                  (view === "saved" &&
                    Boolean(filters.collection) &&
                    collectionLoading)
                }
              >
                {view === "saved" && filters.collection && collectionError ? (
                  <div className={cn("empty")}>
                    <h3>Could not load collection</h3>
                    <p>{collectionError}</p>
                  </div>
                ) : view === "saved" && filters.collection && collectionLoading ? (
                  <p className="text-sm text-muted">Loading collection…</p>
                ) : view === "saved" && filters.collection
                  ? visibleCollectionMembers.map((member) => {
                      if (member.cve_id) {
                        const row = collectionCveRows[member.cve_id];
                        return (
                          <article
                            key={member.id}
                            className={cn("feed-card")}
                          >
                            {row ? (
                              <CveOverviewRow
                                row={row}
                                timezone={timezone}
                                onOpenCve={openCve}
                              />
                            ) : collectionCveLoading ? (
                              <p className="text-sm text-muted">
                                Loading {member.cve_id}…
                              </p>
                            ) : (
                              <button
                                type="button"
                                className="font-mono text-sm text-accent"
                                onClick={() => openCve(member.cve_id!)}
                              >
                                {member.cve_id}
                              </button>
                            )}
                            {member.note ? (
                              <p className="mb-0 text-sm text-muted">
                                {member.note}
                              </p>
                            ) : null}
                          </article>
                        );
                      }
                      const item = items.find(
                        (row) => row.id === member.item_id,
                      );
                      if (item) {
                        return renderFeedItem(
                          item,
                          member.note || undefined,
                        );
                      }
                      if (member.unavailable) {
                        return (
                          <article
                            key={member.id}
                            className={cn("feed-card")}
                          >
                            <p className="text-sm text-muted">
                              Report no longer available.
                            </p>
                            {member.note ? (
                              <p className="mb-0 text-sm text-muted">
                                {member.note}
                              </p>
                            ) : null}
                          </article>
                        );
                      }
                      if (member.item_id && (loading || member.title)) {
                        return (
                          <article
                            key={member.id}
                            className={cn("feed-card")}
                          >
                            {loading ? (
                              <p className="text-sm text-muted">
                                Loading report…
                              </p>
                            ) : (
                              <button
                                type="button"
                                className={cn("feed-open")}
                                onClick={(event) =>
                                  openItem(member.item_id!, event.currentTarget)
                                }
                              >
                                <h3>
                                  <Bidi
                                    text={member.title || "Saved report"}
                                    block
                                  />
                                </h3>
                              </button>
                            )}
                            {member.note ? (
                              <p className="mb-0 text-sm text-muted">
                                {member.note}
                              </p>
                            ) : null}
                          </article>
                        );
                      }
                      return (
                        <article key={member.id} className={cn("feed-card")}>
                          <p className="text-sm text-muted">
                            {loading
                              ? "Loading report…"
                              : "Report could not be loaded."}
                          </p>
                        </article>
                      );
                    })
                  : items.map((item) => renderFeedItem(item))}
              </div>
              {!loading &&
                !collectionLoading &&
                (view === "saved" && filters.collection
                  ? !collectionError && !visibleCollectionMembers.length
                  : !items.length) && (
                <div className={cn("empty")}>
                  <h3>
                    {feedFiltersActive(filters, sinceWindowActive)
                      ? "No matching reports"
                      : view === "saved" && filters.collection
                        ? "This collection is empty"
                        : "No reports in this stream"}
                  </h3>
                  <p>
                    {feedFiltersActive(filters, sinceWindowActive)
                      ? "Try another period, source, or search."
                      : view === "saved" && filters.collection
                        ? "Add saved reports or CVE IDs from the reader, or clear the collection filter."
                        : view === "overview"
                          ? "No reports published today are available. Browse All intelligence for earlier or undated reports."
                          : view === "saved"
                            ? "Save a report from the reader or CVE catalog to see it here."
                            : "Sources have not collected reports yet, or filters may be too narrow."}
                  </p>
                  {error && (
                    <button className={cn("text-button")} onClick={() => loadFeed()}>
                      Retry
                    </button>
                  )}
                  {view === "feed" || view === "saved" ? (
                    <button
                      className={cn("text-button")}
                      onClick={() =>
                        setFilters({
                          ...filters,
                          q: "",
                          source: "",
                          source_kind: "",
                          unread: false,
                          period: "all",
                        })
                      }
                    >
                      Clear filters
                    </button>
                  ) : (
                    <button
                      className={cn("text-button")}
                      onClick={() => go("feed")}
                    >
                      Browse all intelligence
                    </button>
                  )}
                </div>
              )}
              {next && (
                <button
                  className={cn("button secondary load-more")}
                  disabled={loading}
                  onClick={() =>
                    view === "overview"
                      ? go("feed", { period: "today" })
                      : loadFeed(next)
                  }
                >
                  {view === "overview"
                    ? "View all today"
                    : loading
                      ? "Loading…"
                      : "Load more reports"}
                </button>
              )}
            </div>
            {readerBusy ? (
              <ReaderLoading onClose={closeReader} />
            ) : detail && (
              <Reader
                key={detail.id}
                detail={detail}
                posts={items}
                timezone={timezone}
                relations={relations}
                enabled={Boolean(ai?.enabled)}
                onClose={closeReader}
                onOpen={openItem}
                onChanged={async () => {
                  const openId = detail.id;
                  const data = await api<Detail>("/items/" + openId);
                  setDetail((current) =>
                    current?.id === openId ? data : current,
                  );
                  await refreshMeta();
                }}
                onRelations={async () => {
                  await refreshRelations();
                  await loadFeed();
                }}
                onError={fail}
                onState={(key) => changeState(detail, key)}
                aiQueue={aiQueue}
                onOpenJobs={openJobs}
              />
            )}
          </section>
        )}
        {view === "overview" && (
          <>
            <TodayCves
              timezone={timezone}
              onViewAll={() => go("cves", { cve_period: "today" })}
              onError={fail}
            />
            <RecentKevCves
              timezone={timezone}
              windowTimezone={windowTimezone}
              onViewAll={() =>
                go("cves", { cve_period: "7d", cve_sort: "kev_added" })
              }
              onOpenCve={openCve}
              onError={fail}
            />
          </>
        )}
        {view === "sources" && (
          <section className="space-y-6">
            {stats.failed_sources > 0 && !filters.attention && (
              <div className={cn("alert")} role="status">
                <span>
                  {stats.failed_sources.toLocaleString()}{" "}
                  {stats.failed_sources === 1 ? "source needs" : "sources need"}{" "}
                  attention (feeds offline, RSSHub stopped, auth missing, or
                  upstream errors).
                </span>
                <button
                  type="button"
                  className={cn("text-button")}
                  onClick={() => setFilters({ ...filters, attention: true })}
                >
                  Show only those
                </button>
              </div>
            )}
            <div className={cn("section-heading")}>
              <h2>
                {filters.attention
                  ? "Sources needing attention"
                  : "All sources"}{" "}
                <small>{sourceList.length}</small>
              </h2>
              <div className="flex flex-wrap items-center gap-2">
                {filters.attention && (
                  <button
                    className={cn("text-button")}
                    onClick={() => setFilters({ ...filters, attention: false })}
                  >
                    Show all sources
                  </button>
                )}
                {user.role === "admin" && (
                  <button
                    className={cn("button secondary")}
                    disabled={busy}
                    onClick={() => verifyAll()}
                  >
                    Verify all sources
                  </button>
                )}
              </div>
            </div>
            {user.role === "admin" && (
              <OpmlImport
                onDone={() => refreshMeta().catch(fail)}
                rssSourceIds={sources
                  .filter((s) => s.adapter_type === "rss")
                  .map((s) => s.id)}
              />
            )}
            <CveSourcesPanel
              catalog={cveCatalogSources}
              kev={kevCatalogDisplay}
              catalogForAttention={cveCatalogAttentionList}
              userRole={user.role}
              actionBusyId={sourceActionBusyId}
              verifyingSourceIds={verifyingSourceIds}
              timezone={timezone}
              onAction={sourceAction}
              onEdit={setEditing}
              onKevRefresh={
                user.role === "admin"
                  ? () => void refreshKevCatalog()
                  : undefined
              }
              verifyBusy={busy}
              onVerifyAll={
                user.role === "admin"
                  ? () =>
                      void verifyAll(
                        cveCatalogAll.filter((s) => s.enabled).map((s) => s.id),
                        "CVE",
                      )
                  : undefined
              }
            />
            {platforms.map(([kind, label]) => {
              const sectionAll = sources.filter(
                (s) =>
                  s.adapter_type !== "nvd" &&
                  sourcePlatformKind(s.adapter_type) === kind,
              );
              const sectionSources = sourceList.filter(
                (s) =>
                  s.adapter_type !== "nvd" &&
                  sourcePlatformKind(s.adapter_type) === kind,
              );
              if (kind === "other" && sectionAll.length === 0) return null;
              const sectionAttention = summarizeSectionAttention(sectionAll);
              return (
                  <details
                    key={kind}
                    className={cn(
                      "source-collapse source-platform-section" +
                        (sectionAttention.count > 0 ? " border-failure/40" : ""),
                    )}
                    aria-label={label + " sources"}
                  >
                    <summary>
                      <div className="flex w-full flex-wrap items-center gap-2 sm:gap-3">
                        <h3 className="m-0 flex items-center gap-2 text-base font-semibold">
                          <PlatformBadge kind={kind} />
                        </h3>
                        <span className="text-xs text-muted">
                          {sectionAll.length}{" "}
                          {sectionAll.length === 1 ? "source" : "sources"}
                        </span>
                        <SourceSectionAttention
                          sources={sectionAll}
                          compact
                        />
                      </div>
                    </summary>
                  <div className="mt-2 border-t border-line pt-2">
                        {user.role === "admin" && (
                          <div className="mb-2 flex flex-wrap items-center justify-end gap-1">
                            {sectionAll.some((s) => s.enabled) && (
                              <button
                                type="button"
                                className={cn("text-button")}
                                disabled={busy}
                                onClick={() => {
                                  void verifyAll(
                                    sectionAll
                                      .filter((s) => s.enabled)
                                      .map((s) => s.id),
                                    label,
                                  );
                                }}
                              >
                                Verify {label}
                              </button>
                            )}
                            {kind !== "other" && (
                              <button
                                type="button"
                                className={cn("text-button")}
                                onClick={() => {
                                  setError("");
                                  setModal("source:" + kind);
                                }}
                              >
                                <Icon name="plus" />
                                <span className="sm:hidden">Add</span>
                                <span className="hidden sm:inline">
                                  Add {label} source
                                </span>
                              </button>
                            )}
                          </div>
                        )}
                  <SourceSectionAttention sources={sectionAll} />
                  {kind === "youtube" &&
                    user.role === "admin" &&
                    sourceSuggestions.length > 0 && (
                      <div className="mb-3 rounded-card border border-line bg-panel p-3">
                        <h4 className="mt-0 text-sm font-semibold">
                          Suggested channels
                        </h4>
                        <p className="mb-2 text-xs text-muted">
                          Add these explicitly; they are not subscribed
                          automatically at startup.
                        </p>
                        <ul className="m-0 flex list-none flex-col gap-2 p-0">
                          {sourceSuggestions.map((suggestion) => (
                            <li
                              key={suggestion.url}
                              className="flex flex-wrap items-center justify-between gap-2"
                            >
                              <span>
                                <Bidi text={suggestion.name} />
                              </span>
                              <button
                                type="button"
                                className={cn("text-button")}
                                disabled={busy}
                                onClick={() => {
                                  void (async () => {
                                    try {
                                      setBusy(true);
                                      await api("/sources", {
                                        method: "POST",
                                        body: JSON.stringify({
                                          name: suggestion.name,
                                          adapter_type: suggestion.adapter_type,
                                          url: suggestion.url,
                                        }),
                                      });
                                      await refreshMeta();
                                    } catch (e) {
                                      fail(e);
                                    } finally {
                                      setBusy(false);
                                    }
                                  })();
                                }}
                              >
                                Add channel
                              </button>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  {sectionSources.map((s) => (
                    <div className={cn("source-row")} key={s.id}>
                      <div className={cn("source-title")}>
                        <strong>
                          <Bidi text={s.name} />
                        </strong>
                        <span className={cn("tag")}>
                          {sourceLabel(s.adapter_type)}
                        </span>
                        <small>
                          <bdi dir="ltr">{s.url}</bdi>
                        </small>
                      </div>
                      <div className={cn("source-timing")}>
                        <span
                          className={cn(
                            "health-badge " + (s.enabled ? s.health : "paused"),
                          )}
                        >
                          {!s.enabled
                            ? "Paused"
                            : s.health.replaceAll("_", " ")}
                        </span>
                        <small>
                          Last success:{" "}
                          {s.last_success_at
                            ? displayTime(s.last_success_at, timezone)
                            : "Not yet"}
                        </small>
                        {s.health !== "auth_required" && (
                          <small>
                            Next check:{" "}
                            {s.enabled
                              ? displayTime(s.next_due_at, timezone)
                              : "Paused"}
                          </small>
                        )}
                        {s.safe_error_code && (
                          <small className={cn("failure")} title={s.safe_error_code}>
                            {sourceErrorMessage(s.safe_error_code, s.adapter_type)}
                          </small>
                        )}
                        <SourceVerifyingNote
                          active={verifyingSourceIds.has(s.id)}
                        />
                        {user.role === "admin" && (
                          <SourceRunHistory
                            sourceId={s.id}
                            timezone={timezone}
                            refreshKey={sourceHistoryTick}
                            onRetry={() => sourceAction(s, "refresh")}
                            onReconnect={
                              s.adapter_type === "x"
                                ? () => {
                                    setError("");
                                    setStatusNotice("");
                                    setReconnect(s);
                                  }
                                : undefined
                            }
                            onSettings={
                              s.adapter_type === "telegram" || s.adapter_type === "x"
                                ? () => openSettings("integrations")
                                : undefined
                            }
                          />
                        )}
                      </div>
                      {user.role === "admin" && (
                        <div className={cn("row-actions")}>
                          {s.adapter_type === "x" && (
                            <button
                              className={cn("text-button quiet")}
                              disabled={sourceActionBusyId === s.id}
                              onClick={() => {
                                setError("");
                                setStatusNotice("");
                                setReconnect(s);
                              }}
                            >
                              Reconnect X
                            </button>
                          )}
                          <button
                            className={cn("text-button quiet")}
                            disabled={sourceActionBusyId === s.id}
                            onClick={() => setEditing(s)}
                          >
                            Edit
                          </button>
                          <SourceVerifyButton
                            active={verifyingSourceIds.has(s.id)}
                            enabled={
                              s.enabled && sourceActionBusyId !== s.id
                            }
                            onClick={() => sourceAction(s, "verify")}
                          />
                          <button
                            className={cn("text-button quiet")}
                            disabled={sourceActionBusyId === s.id}
                            onClick={() => sourceAction(s, "toggle")}
                          >
                            {s.enabled ? "Pause" : "Resume"}
                          </button>
                          <button
                            className={cn("button secondary")}
                            disabled={
                              !s.enabled || sourceActionBusyId === s.id
                            }
                            onClick={() => sourceAction(s, "refresh")}
                          >
                            <Icon name="refresh" />
                            Refresh
                          </button>
                          <button
                            className={cn("text-button failure")}
                            disabled={sourceActionBusyId === s.id}
                            onClick={() => {
                              setError("");
                              setRemoving(s);
                            }}
                          >
                            Remove
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                  {sectionSources.length === 0 && (
                    <p className="text-sm text-muted">
                      No {label} sources in this section.
                    </p>
                  )}
                  {kind === "x" && user.role === "admin" && (
                    <p className="mt-3 border-t border-line pt-3 text-sm text-muted">
                      X authentication is in{" "}
                      <button
                        type="button"
                        className={cn("text-button")}
                        onClick={() => openSettings("integrations")}
                      >
                        Settings
                      </button>
                      .
                    </p>
                  )}
                  {kind === "telegram" && user.role === "admin" && (
                    <p
                      id="private-telegram"
                      className="mt-3 border-t border-line pt-3 text-sm text-muted"
                    >
                      Private Telegram setup is in{" "}
                      <button
                        type="button"
                        className={cn("text-button")}
                        onClick={() => openSettings("integrations")}
                      >
                        Settings
                      </button>
                      .
                      {privateConfig?.status
                        ? " Status: " + privateConfig.status.replaceAll("_", " ") + "."
                        : ""}
                    </p>
                  )}
                  </div>
                  </details>
              );
            })}
            {!metaReady && (
              <p className="text-sm text-muted" role="status">
                Loading sources…
              </p>
            )}
            {metaReady && !sourceList.length && !filters.attention && (
              <div className={cn("empty")}>No sources here yet.</div>
            )}
            <SourceExport
              sources={sourceList}
              disabled={busy}
              onError={fail}
              onNotice={pushNotification}
              onImported={refreshMeta}
              admin={user.role === "admin"}
            />
          </section>
        )}
        {view === "briefings" &&
          (selected ? (
            <>
              <button
                className={cn("text-button")}
                onClick={() => {
                  history.pushState(null, "", location.href);
                  setReport(null);
                }}
              >
                <Icon name="back" />
                Back to briefings
              </button>
              <BriefingReport
                briefing={selected}
                timezone={timezone}
                busy={busy}
                onRemove={() => setRemovingBriefing(selected)}
              />
            </>
          ) : (
            <div className={cn("briefing-grid")}>
              {briefings.map((b) => (
                <div className={cn("briefing-card surface")} key={b.id}>
                  <button
                    type="button"
                    className="block w-full text-start"
                    onClick={() => {
                      history.pushState(null, "", location.href);
                      setReport(b.id);
                    }}
                  >
                    <small>
                      {displayTime(b.created_at, timezone)} ·{" "}
                      {briefingKindLabel(b.body.kind)}
                    </small>
                    <h2>
                      <Bidi text={b.title} block />
                    </h2>
                    <p>
                      {b.body.items.length} reports
                      {b.body.partial ? " · Partial coverage" : ""}
                    </p>
                    <span>Read briefing →</span>
                  </button>
                  <button
                    type="button"
                    className={cn("text-button failure mt-2")}
                    disabled={busy}
                    aria-label={"Remove briefing " + b.title}
                    onClick={() => setRemovingBriefing(b)}
                  >
                    Remove
                  </button>
                </div>
              ))}
              {!metaReady && (
                <p className="text-sm text-muted" role="status">
                  Loading briefings…
                </p>
              )}
              {metaReady && !briefings.length && (
                <div className={cn("surface empty")}>
                  <h2>No briefings yet</h2>
                  <p>Create a snapshot of your collected reports.</p>
                </div>
              )}
            </div>
          ))}
        {view === "people" &&
          (user.local_only ? (
            <div className={cn("surface empty")}>
              <h2>This workspace has no separate accounts</h2>
              <p>
                Local-only mode was chosen when Lantern was set up. Your
                profile stays in Settings.
              </p>
            </div>
          ) : user.role === "admin" ? (
            <People selfId={user.id} onError={fail} onSelf={setUser} />
          ) : (
            <div className={cn("surface empty")}>
              <h2>Administrators manage people</h2>
              <p>Your own profile stays in Settings.</p>
            </div>
          ))}
        {view === "settings" && (
          <>
            <div
              className="flex flex-wrap gap-2 border-b border-line pb-3"
              role="tablist"
              aria-label="Settings sections"
            >
              {(
                [
                  ["profile", "Profile"],
                  ["ai", "Local AI"],
                  ["integrations", "Integrations"],
                  ["backup", "Backup & restore"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={settingsTab === id}
                  className={
                    "text-button" + (settingsTab === id ? " bg-nav-active" : "")
                  }
                  onClick={() => setSettingsTab(id)}
                >
                  {label}
                </button>
              ))}
            </div>
            {settingsTab === "profile" && (
            <section className={cn("surface settings")}>
              <h2>Your profile</h2>
              <p className={cn("subtle")}>
                {user.local_only
                  ? "Appearance, timezone, and display name stay with this local workspace."
                  : "Appearance, timezone, and display name belong to this account. Another person who signs in keeps their own."}
              </p>
              <div className={cn("setting-row")}>
                <label>
                  Display name
                  <input
                    aria-label="Display name"
                    value={displayName}
                    maxLength={80}
                    onChange={(event) => setDisplayName(event.target.value)}
                  />
                </label>
                <button
                  className={cn("button secondary")}
                  onClick={() => {
                    api<User>("/auth/profile", {
                      method: "PATCH",
                      body: JSON.stringify({ display_name: displayName }),
                    })
                      .then((saved) => {
                        setUser(saved);
                        pushNotification("Display name saved.");
                      })
                      .catch(fail);
                  }}
                >
                  Save name
                </button>
              </div>
              <div className={cn("setting-row")}>
                <label>
                  Appearance
                  <ThemeSelect
                    label="Appearance"
                    value={theme}
                    onChange={setTheme}
                  />
                </label>
                <p>You choose this for your own account.</p>
              </div>
              <div className={cn("setting-row")}>
                <label>
                  Today’s timezone
                  <TimezoneSelect
                    aria-label="Today's timezone"
                    value={timezone}
                    onChange={setTimezone}
                  />
                </label>
                <p>
                  Today uses publication time from midnight in this timezone.
                  Undated reports appear in All intelligence. Mixed-language
                  text runs right to left, with URLs and CVE identifiers kept
                  left to right.
                </p>
              </div>
              <div className={cn("setting-row")}>
                <label>
                  Feed window timezone
                  <TimezoneSelect
                    aria-label="Feed window timezone"
                    value={windowTimezone}
                    onChange={setWindowTimezone}
                  />
                </label>
                <p>
                  24h, 7d, and 30d counts and filters use calendar midnights in
                  this timezone (default UTC). 24h runs from yesterday’s
                  midnight through now. Today’s summary and feed still use
                  Today’s timezone above.
                </p>
              </div>
            </section>
            )}
            {settingsTab === "ai" && (
              <>
                <section className={cn("surface settings")}>
                  <h2>Local AI</h2>
                  <p>
                    {ai?.enabled
                      ? "Configured: " + ai.provider + " · " + ai.model
                      : "No model selected"}
                    <br />
                    Connection: {ai?.connection || "disabled"}
                    <br />
                    Latest generation:{" "}
                    {!ai?.enabled
                      ? "not used while AI is off"
                      : ai.generation_status || "No jobs yet"}
                  </p>
                  <button
                    className={cn("button secondary")}
                    onClick={() => refreshMeta().catch(fail)}
                  >
                    Check connection
                  </button>
                  <p className={cn("footnote")}>
                    Story grouping:{" "}
                    {storyConfig?.mode === "decision"
                      ? "decision model"
                      : "selected local model"}
                    . Automatic checks {storyConfig?.automatic ? "on" : "off"}.
                  </p>
                  {user.role === "admin" && (
                    <AISettings active={ai} onChanged={refreshMeta} onError={fail} />
                  )}
                  {user.role === "admin" && (
                    <StorySettings
                      active={ai}
                      onChanged={refreshMeta}
                      onError={fail}
                    />
                  )}
                  <PromptSettings onError={fail} />
                </section>
              </>
            )}
            {settingsTab === "integrations" && user.role === "admin" && (
              <>
                <SocialStack />
                <XCredentials
                  sources={sources.filter((source) => source.adapter_type === "x")}
                  onChanged={refreshMeta}
                />
                <PrivateTelegram
                  username={user.username}
                  onError={fail}
                  onChanged={refreshMeta}
                />
              </>
            )}
            {settingsTab === "backup" && user.role === "admin" && (
              <AppExport
                disabled={busy}
                onError={fail}
                onNotice={pushNotification}
              />
            )}
          </>
        )}
        </div>
        </div>
      </main>
      {editing && (
        <SourceEdit
          source={editing}
          onClose={() => setEditing(null)}
          onSaved={refreshMeta}
          onError={fail}
        />
      )}
      {removing && (
        <SourceRemove
          source={removing}
          onClose={() => setRemoving(null)}
          onRemoved={async () => {
            pushNotification(
              `${removing.name} removed. Collected reports are kept.`,
            );
            await refreshMeta();
          }}
          onError={fail}
        />
      )}
      {removingBriefing && (
        <BriefingRemove
          briefing={removingBriefing}
          onClose={() => setRemovingBriefing(null)}
          onRemoved={async () => {
            if (report === removingBriefing.id) {
              history.pushState(null, "", location.href);
              setReport(null);
            }
            await refreshMeta();
            pushNotification("Briefing removed.");
          }}
          onError={fail}
        />
      )}
      {(modal === "source" || modal.startsWith("source:")) && (
        <Dialog title="Add source" error={error} onClose={() => setModal("")}>
          <SourceForm
            initialType={
              modal.startsWith("source:") && modal !== "source:other"
                ? modal.split(":")[1]
                : "rss"
            }
            disabled={busy}
            onError={fail}
            onAdded={async () => {
              await refreshMeta();
              setModal("");
            }}
          />
        </Dialog>
      )}
      {modal === "help" && (
        <Dialog title="Keyboard shortcuts" onClose={() => setModal("")}>
          {[
            ["/", "Search"],
            ["j / k", "Move between reports"],
            ["Enter", "Open focused report"],
            ["s", "Save or unsave open item"],
            ["r", "Toggle read state"],
            ["Escape", "Close reader or dialog"],
          ].map(([key, label]) => (
            <p className={cn("shortcut")} key={key}>
              <kbd>{key}</kbd>
              {label}
            </p>
          ))}
        </Dialog>
      )}
      {modal === "schedules" && (
        <Dialog title="Manage schedules" onClose={() => setModal("")} error={error}>
          <Schedules onError={fail} defaultTimezone={timezone} />
        </Dialog>
      )}
      {modal === "jobs" && (
        <Dialog title="Background jobs" onClose={() => setModal("")} error={error}>
          <Jobs timezone={timezone} onError={fail} />
        </Dialog>
      )}
      {modal === "notifications" && (
        <Dialog
          title="Notifications"
          onClose={() => setModal("")}
          error={error}
        >
          <NotificationInbox
            items={notifications}
            timezone={timezone}
            onDismiss={dismissNotification}
            onClearAll={clearNotifications}
          />
        </Dialog>
      )}
      {modal === "briefing" && (
        <Dialog
          title="Create briefing"
          error={error}
          onClose={() => {
            setModal("");
            setBriefingMode("auto");
          }}
        >
          <p>
            Public sources only. Private Telegram posts are excluded from
            briefings.
          </p>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const mode = String(new FormData(e.currentTarget).get("mode"));
              setBusy(true);
              try {
                if (mode === "24h") {
                  await api("/briefings", {
                    method: "POST",
                    body: JSON.stringify({
                      start: new Date(Date.now() - 86400000).toISOString(),
                      end: new Date().toISOString(),
                    }),
                  });
                } else {
                  const day = String(
                    new FormData(e.currentTarget).get("day") || "",
                  );
                  const payload: {
                    timezone: string;
                    mode: "auto" | "titles";
                    day?: string;
                  } = {
                    timezone,
                    mode: mode === "titles" ? "titles" : "auto",
                  };
                  if (day) payload.day = day;
                  await waitForJob(
                    await api<Job>("/daily-summaries", {
                      method: "POST",
                      body: JSON.stringify(payload),
                    }),
                    setStatusNotice,
                  );
                }
                await refreshMeta();
                setModal("");
                setStatusNotice("");
                pushNotification("Briefing saved.");
              } catch (e) {
                fail(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            <label>
              Publication day
              <input
                type="date"
                name="day"
                max={briefingDateMax}
                aria-label="Publication day"
                disabled={briefingMode === "24h"}
              />
            </label>
            <label>
              Content
              <select
                name="mode"
                aria-label="Content"
                value={briefingMode}
                onChange={(e) => setBriefingMode(e.target.value)}
              >
                <option value="auto">
                  Calendar day · AI summary with title fallback
                </option>
                <option value="titles">
                  Calendar day · Titles and original links
                </option>
                <option value="24h">Last 24 hours · Source digest</option>
              </select>
            </label>
            <p className={cn("subtle")}>
              {briefingMode === "24h"
                ? "Uses a rolling 24-hour window ending now. The publication day field does not apply."
                : `Leave the date empty for today (since local midnight). Uses ${timezone}. When AI is unavailable, the result is clearly labelled as a title-only digest.`}
            </p>
            <button className={cn("button")} disabled={busy}>
              {busy ? "Creating…" : "Create briefing"}
            </button>
          </form>
          {busy && (
            <p role="status">{statusNotice || "Preparing briefing…"}</p>
          )}
        </Dialog>
      )}
      {reconnect && (
        <Dialog title="Reconnect X" onClose={() => setReconnect(null)}>
          <XCredentials sources={[reconnect]} onChanged={refreshMeta} />
        </Dialog>
      )}
    </div>
  );
}
function BriefingReport({
  briefing: b,
  timezone,
  busy,
  onRemove,
}: {
  briefing: Briefing;
  timezone: string;
  busy: boolean;
  onRemove: () => void;
}) {
  return (
    <article className={cn("surface briefing")}>
      <div className={cn("section-heading")}>
        <div>
          <div className={cn("eyebrow")}>
            {b.body.kind === "daily_summary"
              ? "AI GENERATED"
              : b.body.kind === "title_digest"
                ? "TITLE DIGEST · NO AI SUMMARY"
                : "SOURCE DIGEST · NO AI SUMMARY"}
            {b.body.partial ? " · PARTIAL" : ""}
          </div>
          <h2>
            <Bidi text={b.title} block />
          </h2>
          <small>{displayTime(b.created_at, timezone)}</small>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a
            className={cn("button secondary")}
            href={"/api/v1/briefings/" + b.id + "/export"}
          >
            Export Markdown
          </a>
          <button
            type="button"
            className={cn("text-button failure")}
            disabled={busy}
            onClick={onRemove}
          >
            Remove briefing
          </button>
        </div>
      </div>
      <p className={cn("subtle")}>{b.body.coverage}</p>
      {b.body.points && (
        <>
          {b.body.provider && b.body.provider !== "none" && (
            <small>
              {b.body.provider}
              {b.body.model_id ? " · " + b.body.model_id : ""}
            </small>
          )}
          <ul className="my-3 list-disc space-y-2 px-5 leading-6 marker:text-accent">
            {b.body.points.map((p, i) => (
              <li key={i} dir={direction(p.text)} className="text-start">
                {(() => {
                  const prefix = briefingPointSourcePrefix(p.source);
                  return prefix ? (
                    <span className={cn("subtle")}>{prefix}</span>
                  ) : null;
                })()}
                <Bidi text={p.text} />{" "}
                <bdi dir="ltr">
                  {(p.evidence_ids ?? p.citation_ids ?? []).map((c) => (
                    <a
                      key={c}
                      href={"#" + refAnchorId(b.id, c, b.body.items)}
                      className="text-accent underline"
                      tabIndex={0}
                    >
                      [{refDisplayLabel(c, b.body.items)}]{" "}
                    </a>
                  ))}
                </bdi>
              </li>
            ))}
          </ul>
        </>
      )}
      {b.body.items.map((m) => (
        <div
          className={cn("briefing-item")}
          id={refAnchorId(
            b.id,
            m.evidence_id || `ev${m.citation}`,
            b.body.items,
          )}
          key={m.evidence_id || m.citation}
        >
          <span>[{m.citation}]</span>
          <div>
            <h3>
              {m.kind === "cve" && m.cve_id ? (
                <bdi dir="ltr" className="font-mono">
                  {m.cve_id}
                </bdi>
              ) : null}
              {m.kind === "cve" && m.cve_id ? " · " : null}
              <Bidi text={m.title} block />
            </h3>
            {m.excerpt && <Bidi text={m.excerpt} block />}
            <small>
              <Bidi text={m.publisher_names?.join(" · ") || ""} />
            </small>
            {m.urls.map((url) => (
              <a
                className={cn("source-link")}
                key={url}
                href={safeLink(url)}
                target="_blank"
                rel="noopener noreferrer"
              >
                <bdi dir="ltr">{url}</bdi>
                <Icon name="external" />
              </a>
            ))}
          </div>
        </div>
      ))}
    </article>
  );
}
function plainText(value: string) {
  return value
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

function excerptAdds(excerpt: string, title: string) {
  const body = plainText(excerpt);
  const heading = plainText(title);
  if (!body || !heading || body === heading || heading.includes(body)) return false;
  return !body.includes(heading) || body.length > heading.length + 24;
}

function Login({
  notice,
  onLogin,
}: {
  notice?: string;
  onLogin: () => Promise<unknown>;
}) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <div className={cn("login-page")}>
      <div className={cn("login-card surface")}>
        <div className={cn("brand")}>
          <LanternMark />
          Lantern
        </div>
        <h1>Sign in</h1>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            setBusy(true);
            try {
              await api("/auth/login", {
                method: "POST",
                body: JSON.stringify({
                  username: data.get("username"),
                  password: data.get("password"),
                }),
              });
              await onLogin();
            } catch (e) {
              setError(e instanceof Error ? e.message : "Sign-in failed");
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Username
            <input name="username" autoComplete="username" required autoFocus />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
          </label>
          {(notice || error) && (
            <p role="alert" className={cn("failure")}>
              {error || notice}
            </p>
          )}
          <p className="text-sm text-muted">
            Signing in here ends other active sessions for this account.
          </p>
          <button className={cn("button")} disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </div>
    </div>
  );
}
