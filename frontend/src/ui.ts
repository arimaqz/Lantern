/** Shared Tailwind recipes. All component styles are generated from Tailwind utilities. */
const control =
  "inline-flex min-h-8 items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium pointer-coarse:min-h-11 disabled:cursor-not-allowed disabled:opacity-50";
const panel = "rounded-lg border border-line bg-panel";
const recipes: Record<string, string> = {
  "ai-config":
    "my-5 flex flex-wrap items-end gap-3 [&_label]:min-w-[10rem] [&_label]:flex-1 [&_label]:max-w-sm",
  "preview-result":
    "mt-4 rounded-lg border border-line bg-raised p-4 text-sm leading-7",
  "digest-sources": "mt-5 space-y-2",

  "app-shell": "min-h-screen",
  "skip-link":
    "fixed -top-24 left-4 z-100 rounded-lg bg-accent px-4 py-3 text-on-accent focus:top-3",
  sidebar:
    "relative z-20 flex w-full flex-row flex-wrap items-center border-b border-line bg-sidebar px-3 pt-4 pb-2 md:fixed md:inset-y-0 md:left-0 md:w-48 md:flex-col md:flex-nowrap md:items-stretch md:border-r md:border-b-0 md:px-2.5 md:py-5",
  brand:
    "mb-2 flex items-center gap-2.5 px-2 text-xl font-semibold tracking-normal text-ink no-underline md:mb-5 [&_svg]:h-7 [&_svg]:w-6 [&_svg]:shrink-0 [&_svg]:text-accent",
  "nav-item":
    "flex min-h-9 min-w-0 items-center gap-1.5 rounded-md px-1.5 py-2 text-start text-sm font-medium whitespace-nowrap hover:bg-raised hover:text-ink max-md:shrink md:w-full md:gap-2 md:px-2.5 pointer-coarse:min-h-11 [&_small]:ms-auto [&_small]:text-xs",
  "sidebar-bottom":
    "mt-2 flex justify-end px-1 md:static md:mt-auto md:block md:px-0 md:pt-5",
  "local-status": "m-2.5 hidden items-center gap-2 md:flex",
  "status-dot": "inline-block size-2 shrink-0 rounded-full",
  "account-menu":
    "relative md:mt-3 md:border-t md:border-line md:px-2 md:pt-3 [&>summary]:flex [&>summary]:min-h-8 [&>summary]:items-center [&>summary]:gap-2 [&>summary]:list-none [&>summary]:text-[13px] [&>summary_svg:last-child]:ms-auto [&>div]:z-30 [&>div]:mt-2 [&>div]:grid [&>div]:w-full [&>div]:gap-1 [&>div]:rounded-lg [&>div]:border [&>div]:border-line [&>div]:bg-panel [&>div]:p-2 md:[&>div]:absolute md:[&>div]:right-0 md:[&>div]:bottom-full md:[&>div]:mb-2 md:[&>div]:w-44 md:[&>div]:shadow-xl dark:md:[&>div]:shadow-none",
  topbar:
    "flex min-h-12 items-center justify-end gap-3 border-b border-line text-[13px] text-muted",
  "topbar-right": "flex items-center gap-1 sm:gap-2",
  "ai-indicator": "max-w-48 text-xs! text-muted!",
  "page-heading":
    "flex flex-wrap items-start justify-between gap-3 pt-4 pb-2 md:pt-5 [&>div:first-child]:max-md:basis-full [&>div:last-child]:max-md:basis-full [&_h1]:leading-tight [&_p]:mt-1 [&_p]:mb-0 [&_p]:max-w-2xl [&_p]:text-[13px] [&_p]:leading-5 [&_p]:text-muted",
  "page-footer":
    "mt-6 flex justify-between gap-3 border-t border-line py-4 text-xs text-muted",
  icon: "size-4 shrink-0 align-middle",
  "icon-button":
    "inline-flex size-8 shrink-0 items-center justify-center rounded-md p-1.5 text-muted hover:bg-raised hover:text-ink aria-pressed:bg-nav-active aria-pressed:text-accent aria-pressed:[&_svg_path]:fill-current disabled:opacity-50 pointer-coarse:size-11",
  "text-button":
    "inline-flex min-h-8 items-center gap-1.5 rounded-md px-2 py-1.5 text-[13px] font-medium text-accent hover:bg-raised disabled:opacity-50 pointer-coarse:min-h-11",
  "row-actions": "flex flex-wrap items-center justify-end gap-x-1 gap-y-1",
  surface: `${panel} p-4`,
  "page-sections": "flex flex-col gap-8 pb-8",
  "section-group": "flex flex-col gap-3",
  "section-heading":
    "mb-3 flex flex-wrap items-center justify-between gap-3 [&_p]:mt-1 [&_p]:mb-0",
  eyebrow: "text-[11px] font-semibold tracking-wider text-muted",
  tag: "inline-flex items-center gap-1 rounded-md border border-line bg-raised px-2 py-1 text-xs font-medium whitespace-nowrap text-muted",
  "filter-chip":
    "inline-flex min-h-8 items-center rounded-md border border-line bg-raised px-2.5 py-1 text-xs font-medium text-ink hover:bg-nav-active pointer-coarse:min-h-11",
  subtle: "text-muted",
  footnote: "text-sm text-muted",
  failure: "text-failure",
  "reader-meta": "text-xs leading-6 text-muted",
  alert:
    "flex flex-wrap items-start justify-between gap-3 rounded-lg border border-line bg-raised px-3 py-2.5 text-[13px] leading-5 [&_button]:ms-auto [&_button]:shrink-0",
  error: "text-failure",
  stats: "grid grid-cols-2 gap-3 xl:grid-cols-4",
  stat: `${panel} grid gap-2 p-4 text-start hover:bg-raised [&>span]:text-xs [&>span]:font-medium [&>span]:text-muted [&>strong]:text-[1.75rem] [&>strong]:leading-none [&>strong]:font-semibold [&>strong]:tracking-tight`,
  "collection-status": "flex flex-wrap items-center gap-2 text-[13px]",
  "daily-summary": "[&_.section-heading]:mb-0",
  "daily-result":
    "mt-3 border-t border-line pt-3 [&>summary]:text-accent [&_.eyebrow]:mt-3",
  "source-collapse":
    "rounded-lg border border-line bg-panel p-3 sm:p-4 [&>summary]:flex [&>summary]:cursor-pointer [&>summary]:list-none [&>summary]:flex-wrap [&>summary]:items-center [&>summary]:justify-between [&>summary]:gap-2 [&>summary::-webkit-details-marker]:hidden [&>summary::marker]:hidden",
  intelligence: "grid items-start gap-6",
  "feed-panel": "@container min-w-0",
  "feed-toolbar":
    "my-3 flex flex-wrap items-center gap-2 [&_select]:min-h-8 [&_select]:flex-[1_1_120px] [&_select]:text-[13px] sm:[&_select]:max-w-44 sm:[&_select]:flex-none",
  "feed-view-options":
    "feed-view-options relative z-20 shrink-0 [&>summary]:list-none [&>summary::-webkit-details-marker]:hidden",
  "feed-view-options-panel":
    "mt-1 flex w-[min(calc(100vw_-_2rem),14rem)] flex-col gap-2 rounded-lg border border-line bg-panel p-2 shadow-md sm:absolute sm:start-0 sm:top-full",
  "search-box":
    "flex min-h-8 min-w-32 flex-[1_1_160px] items-center gap-2 rounded-md border border-line bg-page px-2.5 [&_.icon]:text-muted [&_input]:w-full [&_input]:border-0 [&_input]:bg-transparent [&_input]:px-0 [&_input]:shadow-none",
  check:
    "flex! min-h-8 flex-row! items-center gap-1.5 text-[13px] whitespace-nowrap text-muted pointer-coarse:min-h-11",
  "display-toolbar":
    "flex flex-wrap items-center justify-between gap-2 pb-3 [&>div]:flex [&>div]:gap-1.5 [&_select]:px-2 [&_select]:py-1.5 [&_select]:text-xs",
  "feed-list": "grid gap-2",
  "columns-1": "grid-cols-1",
  "columns-2": "grid-cols-1 @md:grid-cols-2",
  "columns-3": "grid-cols-1 @md:grid-cols-2 @2xl:grid-cols-3",
  "feed-card":
    "flex min-w-0 flex-col rounded-lg border border-line bg-panel p-3 hover:bg-raised in-[.density-compact]:px-3 in-[.density-compact]:py-2",
  "feed-meta":
    "flex flex-wrap items-center gap-2 text-[13px] text-muted",
  "feed-open":
    "block min-w-0 flex-1 py-2 text-start [&_h3]:text-base [&_h3]:leading-snug [&_h3]:font-semibold [&_h3]:text-ink hover:[&_h3]:text-accent in-[.is-read]:[&_h3]:font-normal in-[.is-read]:[&_h3]:text-muted",
  excerpt: "mt-1 line-clamp-2 text-[13px] leading-6 text-muted",
  "excerpt-one": "line-clamp-1 text-[13px] leading-5 text-muted",
  command:
    "mt-3 grid gap-1 [&_pre]:m-0 [&_pre]:px-3 [&_pre]:py-2 [&_pre]:text-xs [&_span]:text-xs [&_span]:font-medium [&_span]:text-muted",
  "feed-card-bottom":
    "mt-1 flex items-center justify-between gap-2 [&_small]:text-xs",
  "story-count":
    "mt-2 border-t border-line pt-2 text-start text-xs leading-5 text-accent",
  "load-more": "mx-auto mt-5 flex w-fit",
  "cve-results": "grid gap-4",
  "cve-card-body": "flex min-w-0 flex-col gap-1",
  empty: "px-3 py-9 text-center text-muted [&_h2]:text-ink [&_h3]:text-ink",
  reader: `${panel} sticky top-4 max-h-[calc(100dvh-2rem)] min-w-0 overflow-auto [scrollbar-gutter:stable] focus:outline-none`,
  "reader-tools":
    "sticky top-0 z-10 flex items-center justify-end border-b border-line bg-panel px-3 py-1.5",
  "reader-content":
    "p-4 [&>h2]:mt-2.5 [&>h2]:mb-1.5 [&>h2]:text-base [&>h2]:leading-snug [&>h2]:font-semibold",
  "reader-actions": "my-3 flex flex-wrap items-center gap-2",
  "reader-tabs":
    "my-3 flex gap-1 border-b border-line [&_button]:min-h-8 [&_button]:border-b-2 [&_button]:border-transparent [&_button]:px-2.5 [&_button]:py-2 [&_button]:text-sm [&_button]:font-medium [&_button]:text-muted [&_button[aria-selected=true]]:border-accent [&_button[aria-selected=true]]:text-accent",
  "source-text":
    "py-2 pb-4 text-article font-normal whitespace-pre-wrap wrap-anywhere",
  bidi: "max-w-full text-start wrap-anywhere [unicode-bidi:plaintext] rtl:font-persian rtl:leading-relaxed rtl:tracking-normal",
  summary:
    "my-3 rounded-lg border border-line p-3.5 text-sm leading-6 [&_.eyebrow]:mb-2 [&_ul]:list-disc [&_ul]:ps-5 [&_li]:my-2",
  "source-footer":
    "mt-3 border-t border-line pt-3 text-[13px] [&>a]:my-2 [&>a]:block [&>a]:no-underline [&_small]:mt-0.5 [&_small]:block [&_small]:wrap-anywhere",
  "coverage-report":
    "block w-full border-b border-line py-2.5 text-start leading-6 hover:text-accent [&_small]:mt-0.5 [&_small]:block",
  "relationship-list": "space-y-3 pt-4",
  "relationship-card":
    "grid gap-2 border-t border-line py-3 [&>button]:text-start [&>button]:text-accent",
  "source-row":
    "grid items-start gap-3 border-t border-line py-3 lg:grid-cols-[minmax(180px,1fr)_minmax(150px,.8fr)_minmax(14rem,auto)] lg:[&_.row-actions]:min-w-[14rem] lg:[&_.row-actions]:justify-end",
  "source-title":
    "flex min-w-0 flex-wrap items-center gap-2 [&_small]:basis-full [&_small]:wrap-anywhere",
  "source-timing": "grid gap-0.5 text-xs",
  "health-badge":
    "w-fit rounded-md border border-line bg-raised px-2 py-1 text-xs font-medium text-muted",
  "source-form":
    "[&_form]:grid [&_form]:gap-3 [&_h2]:mb-3 [&_p]:text-sm [&_.form-grid]:grid [&_.form-grid]:gap-3 [&_.form-grid]:sm:grid-cols-2",
  settings: "[&_form]:grid [&_form]:gap-3 [&_h3]:my-3 [&_p]:text-sm",
  "prompt-text": "min-h-36 w-full leading-6",
  "setting-row":
    "flex flex-col items-start gap-2 border-t border-line py-3 first-of-type:mt-3 [&_label]:w-full [&_label]:max-w-sm [&_p]:mb-0 [&_p]:max-w-xl [&_p]:text-muted",
  "briefing-grid": "grid gap-3 xl:grid-cols-2 2xl:grid-cols-3",
  "briefing-card":
    "mb-0! text-start hover:bg-raised [&_h2]:my-2 [&>span]:text-[13px] [&>span]:font-medium [&>span]:text-accent",
  briefing: "mt-3 [&_ul]:list-disc [&_ul]:ps-5 [&_li]:my-2 [&_li]:leading-6",
  "briefing-item":
    "flex items-start gap-3 border-t border-line py-3 [&>span]:pt-0.5 [&>span]:text-xs [&>span]:text-muted [&>div]:min-w-0 [&>div]:flex-1 [&_small]:mt-1 [&_small]:block [&_h3]:mb-1.5",
  "source-link":
    "mt-2 flex items-center gap-2 text-xs wrap-anywhere [&_bdi]:min-w-0",
  modal:
    `${panel} m-auto w-[min(38rem,calc(100vw-2rem))] max-h-[calc(100dvh-2rem)] overflow-auto p-5 text-ink shadow-lg dark:shadow-none backdrop:bg-slate-950/75 dark:backdrop:bg-black/70 [&>.surface]:m-0 [&>.surface]:border-0 [&>.surface]:p-0 [&_form]:grid [&_form]:gap-3 [&_label]:text-[13px] [&_li]:my-2 [&_li]:leading-6 [&_pre]:rounded-lg [&_pre]:border [&_pre]:border-line [&_pre]:bg-page [&_pre]:p-3`,
  "feed-list-busy": "opacity-60 transition-opacity",
  "unread-dot": "size-2 shrink-0 rounded-full bg-accent",
  "dialog-heading": "mb-3 flex items-center justify-between gap-3",
  "modal-close": "float-right",
  "reader-mobile":
    "w-[min(46rem,calc(100vw-1.25rem))]! max-h-[calc(100dvh-1.25rem)]! [&_.reader-tools]:static [&_.reader-tools]:px-0 [&_.reader-content]:px-0 [&_h2]:text-base [&_h2]:font-semibold [&_h2]:leading-snug",
  shortcut: "flex items-center gap-5",
  boot: "grid min-h-screen place-items-center p-6",
  "login-page": "grid min-h-screen place-items-center p-6",
  "login-card":
    "w-full max-w-sm p-8! [&_.brand]:mb-8 [&_.brand]:px-0 [&_form]:my-6 [&_form]:grid [&_form]:gap-4 [&_label]:text-sm [&_input]:min-h-10 [&_button]:w-full [&_p]:text-muted",
};
export function cn(value: string): string {
  const names = value.trim().split(/\s+/).filter(Boolean);
  const classes = names.flatMap((name) =>
    recipes[name] ? [recipes[name]] : [],
  );
  if (names.includes("button"))
    classes.push(
      control,
      names.includes("secondary")
        ? "border border-raised bg-panel text-ink hover:bg-raised"
        : "border border-transparent bg-accent text-on-accent hover:brightness-110",
    );
  if (names.includes("nav-item"))
    classes.push(
      names.includes("active")
        ? "bg-nav-active font-medium text-accent md:shadow-[inset_2px_0_0_var(--color-accent)]"
        : "text-muted",
    );
  if (names.includes("status-dot"))
    classes.push(names.includes("muted") ? "bg-muted" : "bg-success");
  if (names.includes("text-button") && names.includes("quiet"))
    classes.push("text-muted! hover:text-ink");
  if (names.includes("alert") && names.includes("error"))
    classes.push("border-failure/40 bg-failure/10");
  if (names.includes("stat") && names.includes("attention"))
    classes.push("border-failure/40 [&>strong]:text-failure");
  if (names.includes("feed-card") && names.includes("flat"))
    classes.push(
      "rounded-none! border-x-0! border-t-0! bg-transparent! px-1! py-2.5! hover:bg-raised! last:border-b-0!",
    );
  if (names.includes("feed-card") && names.includes("selected"))
    classes.push("border-accent! bg-nav-active!");
  if (names.includes("health-badge"))
    classes.push(
      names.includes("paused")
        ? "text-muted!"
        : names.includes("healthy")
          ? "text-success!"
          : ["failed", "auth_required", "unavailable", "access_revoked"].some(
                (n) => names.includes(n),
              )
            ? "text-failure!"
            : "",
    );
  if (names.includes("intelligence"))
    classes.push(
      names.includes("has-reader")
        ? "grid-cols-1 lg:grid-cols-[minmax(20rem,1fr)_minmax(24rem,1fr)]"
        : "grid-cols-1",
    );
  return [...new Set([...names, ...classes].join(" ").split(/\s+/))].join(" ");
}
