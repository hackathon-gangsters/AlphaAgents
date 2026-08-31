import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import type { RuntimeJob, SymbolHit, WatchEntry } from "@/api/runtimeTypes";
import { searchSymbols } from "@/api/watchlistClient";
import { Badge, Button, Card, TextArea } from "@/components/ui";
import { useWatchlist } from "@/hooks/useWatchlist";
import { ProductNavigation } from "./ProductNavigation";
import {
  changeToneClass,
  formatChange,
  formatPrice,
  timeAgo,
} from "./tickerFormat";

interface TickerDashboardProps {
  jobs: RuntimeJob[];
  isSubmitting: boolean;
  error: string | null;
  onSubmit: (question: string) => Promise<void>;
  onSelectRun: (jobId: string) => void;
}

type HomepageView = "research" | "watchlist";

function selectedView(searchParams: URLSearchParams): HomepageView {
  return searchParams.get("view") === "watchlist" ? "watchlist" : "research";
}

export function TickerDashboard({
  jobs,
  isSubmitting,
  error,
  onSubmit,
  onSelectRun,
}: TickerDashboardProps) {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const view = selectedView(searchParams);

  const setView = (nextView: HomepageView) => {
    const nextParams = new URLSearchParams(searchParams);
    if (nextView === "watchlist") {
      nextParams.set("view", "watchlist");
    } else {
      nextParams.delete("view");
    }
    setSearchParams(nextParams);
  };

  return (
    <main className="homepage-brand-wash relative flex h-screen flex-col overflow-hidden text-content">
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="flex justify-center px-4 pt-4 sm:px-6 sm:pt-6">
          <HackathonAttribution />
        </div>
        <ProductNavigation
          activeView={view}
          jobs={jobs}
          onResearch={() => setView("research")}
          onWatchlist={() => setView("watchlist")}
          onSelectRun={onSelectRun}
        />
        {view === "research" ? (
          <ResearchStart
            isSubmitting={isSubmitting}
            error={error}
            onSubmit={onSubmit}
          />
        ) : (
          <WatchlistHome
            jobs={jobs}
            onOpenTicker={(symbol) => navigate(`/tickers/${symbol}`)}
          />
        )}
      </div>
    </main>
  );
}

function HackathonAttribution() {
  return (
    <a
      href="https://allthingsagentichackathon.devpost.com/"
      target="_blank"
      rel="noreferrer"
      aria-label="All Things Agentic Hackathon — opens in a new tab"
      className="inline-flex rounded-full transition hover:opacity-80 focus-visible:outline-none"
    >
      <Badge
        tone="neutral"
        className="flex-wrap justify-center gap-x-1.5 gap-y-0.5 bg-surface/80 px-3 py-1 text-left leading-snug shadow-card backdrop-blur-sm"
      >
        <span aria-hidden="true" className="flex items-center gap-1">
          <span className="size-1.5 rounded-full bg-brand-blue" />
          <span className="size-1.5 rounded-full bg-brand-red" />
          <span className="size-1.5 rounded-full bg-brand-yellow" />
          <span className="size-1.5 rounded-full bg-brand-green" />
        </span>
        <span>Built for the All Things Agentic Hackathon</span>
        <span aria-hidden="true">·</span>
        <span>Powered by Google Antigravity</span>
      </Badge>
    </a>
  );
}

function ResearchStart({
  isSubmitting,
  error,
  onSubmit,
}: Pick<TickerDashboardProps, "isSubmitting" | "error" | "onSubmit">) {
  return (
    <section className="flex flex-1 items-center justify-center overflow-y-auto px-6 pb-16 pt-8">
      <div className="w-full max-w-3xl text-center">
        <div
          aria-hidden="true"
          className="mx-auto mb-5 flex w-fit items-end gap-1.5"
        >
          <span className="h-5 w-2 rounded-full bg-brand-blue" />
          <span className="h-8 w-2 rounded-full bg-brand-red" />
          <span className="h-6 w-2 rounded-full bg-brand-yellow" />
          <span className="h-10 w-2 rounded-full bg-brand-green" />
        </div>
        <h1 className="text-4xl font-semibold tracking-tight text-content sm:text-5xl">
          Alpha <span className="text-primary">Agents</span>
        </h1>
        <p className="mx-auto mt-4 max-w-xl text-sm leading-relaxed text-content-muted sm:text-base">
          Multi-agent quantitative research platform built to discover and
          validate investment strategies.
        </p>
        <ResearchComposer
          isSubmitting={isSubmitting}
          error={error}
          onSubmit={onSubmit}
        />
      </div>
    </section>
  );
}

function ResearchComposer({
  isSubmitting,
  error,
  onSubmit,
}: Pick<TickerDashboardProps, "isSubmitting" | "error" | "onSubmit">) {
  const [question, setQuestion] = useState("");
  const [placeholderIndex, setPlaceholderIndex] = useState(0);
  const [isPlaceholderVisible, setIsPlaceholderVisible] = useState(true);
  const [displayedPreviewText, setDisplayedPreviewText] = useState<
    string | null
  >(null);
  const [isPreviewVisible, setIsPreviewVisible] = useState(false);
  const previewFadeTimerRef = useRef<number | null>(null);
  const shouldShowPlaceholder = !question.trim() && !displayedPreviewText;

  const clearPreviewFadeTimer = () => {
    if (previewFadeTimerRef.current !== null) {
      window.clearTimeout(previewFadeTimerRef.current);
      previewFadeTimerRef.current = null;
    }
  };

  const showSuggestionPreview = (suggestion: string) => {
    if (question.trim()) return;
    clearPreviewFadeTimer();
    setDisplayedPreviewText(suggestion);
    window.requestAnimationFrame(() => setIsPreviewVisible(true));
  };

  const clearSuggestionPreview = () => {
    clearPreviewFadeTimer();
    setIsPreviewVisible(false);
    previewFadeTimerRef.current = window.setTimeout(() => {
      setDisplayedPreviewText(null);
    }, PREVIEW_FADE_MS);
  };

  useEffect(
    () => () => {
      clearPreviewFadeTimer();
    },
    [],
  );

  useEffect(() => {
    if (!shouldShowPlaceholder) return undefined;

    const showFrame = window.requestAnimationFrame(() =>
      setIsPlaceholderVisible(true),
    );
    let fadeTimer: number | null = null;
    const rotationTimer = window.setInterval(() => {
      setIsPlaceholderVisible(false);
      fadeTimer = window.setTimeout(() => {
        setPlaceholderIndex(
          (currentIndex) => (currentIndex + 1) % ROTATING_PLACEHOLDERS.length,
        );
        setIsPlaceholderVisible(true);
      }, PLACEHOLDER_FADE_MS);
    }, PLACEHOLDER_ROTATION_MS);

    return () => {
      window.cancelAnimationFrame(showFrame);
      window.clearInterval(rotationTimer);
      if (fadeTimer !== null) window.clearTimeout(fadeTimer);
    };
  }, [shouldShowPlaceholder]);

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    const value = question.trim();
    if (!value || isSubmitting) return;
    await onSubmit(value);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter" || event.shiftKey) return;
    event.preventDefault();
    void submit();
  };

  return (
    <form onSubmit={submit} className="mx-auto mt-8 max-w-2xl text-left">
      <div className="relative">
        <TextArea
          value={question}
          onChange={(event) => {
            setQuestion(event.target.value);
            if (event.target.value.trim()) clearSuggestionPreview();
          }}
          onKeyDown={onKeyDown}
          rows={3}
          aria-label="Research question"
          className="relative z-10 w-full rounded-2xl bg-surface/90 px-4 py-3 text-base shadow-card backdrop-blur-sm focus:!border-primary focus:!ring-2 focus:!ring-primary-border focus-visible:!outline-none"
        />
        <p
          aria-hidden="true"
          className={`pointer-events-none absolute left-4 right-4 top-3 z-20 text-base text-content-muted transition-opacity duration-200 motion-reduce:transition-none ${
            shouldShowPlaceholder && isPlaceholderVisible
              ? "opacity-100"
              : "opacity-0"
          }`}
        >
          {ROTATING_PLACEHOLDERS[placeholderIndex]}
        </p>
        <p
          aria-hidden="true"
          className={`pointer-events-none absolute left-4 right-4 top-3 z-20 text-base text-content-muted transition-opacity duration-200 motion-reduce:transition-none ${
            !question.trim() && displayedPreviewText && isPreviewVisible
              ? "opacity-100"
              : "opacity-0"
          }`}
        >
          {displayedPreviewText ?? ""}
        </p>
      </div>
      <div className="mt-3 flex justify-end">
        <Button type="submit" disabled={isSubmitting || !question.trim()}>
          {isSubmitting ? "Starting..." : "Start research"}
        </Button>
      </div>
      {error ? <p className="mt-2 text-sm text-danger">{error}</p> : null}
      <div className="mt-5 flex flex-wrap justify-center gap-2.5">
        {SUGGESTIONS.map((suggestion, index) => (
          <button
            key={suggestion}
            type="button"
            onMouseEnter={() => showSuggestionPreview(suggestion)}
            onMouseLeave={clearSuggestionPreview}
            onFocus={() => showSuggestionPreview(suggestion)}
            onBlur={clearSuggestionPreview}
            onClick={() => {
              clearSuggestionPreview();
              setQuestion(suggestion);
            }}
            className={`max-w-sm rounded-full border px-3 py-1.5 text-left text-xs text-content-secondary shadow-card transition hover:-translate-y-0.5 hover:text-content ${SUGGESTION_TONES[index]}`}
          >
            {suggestion}
          </button>
        ))}
      </div>
    </form>
  );
}

const ROTATING_PLACEHOLDERS = [
  "What strategies can I try with AAPL?",
  "Could momentum strategies work with NVDA?",
  "Performance of mean-reversion strategies on MSFT?",
  "Any investment ideas for AMZN?",
  "How should I go about trading TSLA?",
];
const SUGGESTIONS = ROTATING_PLACEHOLDERS.slice(0, 4);
const SUGGESTION_TONES = [
  "border-primary-border bg-primary-soft/80 hover:border-brand-blue",
  "border-brand-red-border bg-brand-red-soft/80 hover:border-brand-red",
  "border-brand-yellow-border bg-brand-yellow-soft/80 hover:border-brand-yellow",
  "border-brand-green-border bg-brand-green-soft/80 hover:border-brand-green",
];
const PLACEHOLDER_ROTATION_MS = 4_000;
const PLACEHOLDER_FADE_MS = 200;
const PREVIEW_FADE_MS = 200;

function WatchlistHome({
  jobs,
  onOpenTicker,
}: {
  jobs: RuntimeJob[];
  onOpenTicker: (symbol: string) => void;
}) {
  const {
    watchlist,
    addTicker,
    removeTicker,
    isLoading,
    error,
    isAdding,
    addError,
  } = useWatchlist();

  return (
    <div className="flex-1 overflow-y-auto px-6 py-8">
      <div className="mx-auto w-full max-w-xl">
        <header className="mb-5 text-center">
          <h1 className="text-2xl font-semibold tracking-tight">Watchlist</h1>
          <p className="mt-1 text-sm text-content-muted">
            Monitor selected stocks. When one makes a significant price move,
            Alpha Agents automatically analyzes what is driving it.
          </p>
        </header>

        {error ? (
          <p role="alert" className="mb-4 text-sm text-danger">
            Unable to load your watchlist: {error}
          </p>
        ) : null}

        <AddTickerForm onAdd={addTicker} isAdding={isAdding} error={addError} />
        <TickerList
          watchlist={watchlist}
          jobs={jobs}
          isLoading={isLoading}
          loadError={error}
          onOpen={onOpenTicker}
          onRemove={removeTicker}
        />
      </div>
    </div>
  );
}

interface AddTickerFormProps {
  onAdd: (symbol: string) => Promise<unknown>;
  isAdding: boolean;
  error: string | null;
}

function AddTickerForm({ onAdd, isAdding, error }: AddTickerFormProps) {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SymbolHit[]>([]);
  const [isOpen, setIsOpen] = useState(false);
  const [addedSymbol, setAddedSymbol] = useState<string | null>(null);
  const boxRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const trimmed = query.trim();
    let cancelled = false;
    const handle = window.setTimeout(async () => {
      if (!trimmed) {
        if (!cancelled) {
          setHits([]);
          setIsOpen(false);
        }
        return;
      }
      try {
        const results = await searchSymbols(trimmed, 8);
        if (!cancelled) {
          setHits(results);
          setIsOpen(true);
        }
      } catch {
        if (!cancelled) setHits([]);
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(handle);
    };
  }, [query]);

  useEffect(() => {
    const onPointerDown = (event: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(event.target as Node))
        setIsOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, []);

  const commit = async (symbol: string) => {
    await onAdd(symbol);
    setAddedSymbol(symbol);
    setQuery("");
    setHits([]);
    setIsOpen(false);
  };

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const chosen = hits[0]?.symbol ?? query.trim().toUpperCase();
    if (!chosen || isAdding) return;
    await commit(chosen);
  };

  return (
    <div ref={boxRef} className="relative mb-4 w-full">
      <form onSubmit={onSubmit} className="flex items-stretch gap-2">
        <div className="relative flex-1">
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onFocusCapture={() => hits.length > 0 && setIsOpen(true)}
            placeholder="Search by ticker or company (e.g. NVDA, AAPL)"
            className="h-10 w-full rounded-lg border border-border-strong bg-surface px-3 text-sm text-content placeholder:text-content-muted focus:!border-primary focus:!ring-0 focus-visible:!outline-none"
          />
          {isOpen && hits.length > 0 ? (
            <div className="absolute z-30 mt-1 w-full overflow-hidden rounded-lg border border-border-strong bg-surface shadow-popover">
              {hits.map((hit) => (
                <button
                  key={hit.symbol}
                  type="button"
                  onClick={() => void commit(hit.symbol)}
                  className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm transition hover:bg-primary-soft"
                >
                  <span className="font-semibold text-content">
                    {hit.symbol}
                  </span>
                  <span className="truncate text-xs text-content-muted">
                    {hit.name}
                  </span>
                </button>
              ))}
            </div>
          ) : null}
        </div>
        <Button
          type="submit"
          className="w-20 shrink-0"
          disabled={isAdding || !query.trim()}
        >
          {isAdding ? "Adding..." : "Add"}
        </Button>
      </form>
      {error ? <p className="mt-2 text-sm text-danger">{error}</p> : null}
      {addedSymbol && !error ? (
        <p role="status" className="mt-2 text-sm text-success">
          Added {addedSymbol} — monitoring is active.
        </p>
      ) : null}
    </div>
  );
}

type WatchlistStatus =
  | "running"
  | "pending"
  | "failed"
  | "report-ready"
  | "watching";

interface TickerListProps {
  watchlist: WatchEntry[];
  jobs: RuntimeJob[];
  isLoading: boolean;
  loadError: string | null;
  onOpen: (symbol: string) => void;
  onRemove: (symbol: string) => Promise<unknown>;
}

interface WatchlistRow {
  entry: WatchEntry;
  status: WatchlistStatus;
  activityAt: number;
}

const STATUS_PRESENTATION: Record<
  WatchlistStatus,
  { label: string; tone: "neutral" | "primary" | "success" | "danger" }
> = {
  running: { label: "Running", tone: "primary" },
  pending: { label: "Pending", tone: "neutral" },
  failed: { label: "Failed", tone: "danger" },
  "report-ready": { label: "Report ready", tone: "success" },
  watching: { label: "Watching", tone: "neutral" },
};

const STATUS_RANK: Record<WatchlistStatus, number> = {
  running: 0,
  pending: 1,
  failed: 2,
  "report-ready": 3,
  watching: 4,
};

function watchlistRows(
  watchlist: WatchEntry[],
  jobs: RuntimeJob[],
): WatchlistRow[] {
  const jobsById = new Map(jobs.map((job) => [job.job_id, job]));

  return watchlist
    .map((entry) => {
      const job = entry.last_job_id
        ? jobsById.get(entry.last_job_id)
        : undefined;
      const status: WatchlistStatus =
        job?.status === "running"
          ? "running"
          : job?.status === "queued"
            ? "pending"
            : job?.status === "failed"
              ? "failed"
              : entry.last_job_id
                ? "report-ready"
                : "watching";
      return {
        entry,
        status,
        activityAt:
          job?.updated_at ??
          entry.last_triggered_at ??
          entry.last_checked_at ??
          entry.added_at,
      };
    })
    .sort((left, right) => {
      const statusDelta = STATUS_RANK[left.status] - STATUS_RANK[right.status];
      if (statusDelta !== 0) return statusDelta;
      if (left.status === "watching") {
        const movementDelta =
          Math.abs(right.entry.last_change_pct ?? 0) -
          Math.abs(left.entry.last_change_pct ?? 0);
        if (movementDelta !== 0) return movementDelta;
      } else if (left.activityAt !== right.activityAt) {
        return right.activityAt - left.activityAt;
      }
      return left.entry.symbol.localeCompare(right.entry.symbol);
    });
}

function TickerList({
  watchlist,
  jobs,
  isLoading,
  loadError,
  onOpen,
  onRemove,
}: TickerListProps) {
  if (isLoading) {
    return (
      <Card
        tone="subtle"
        className="p-8 text-center text-sm text-content-muted"
      >
        Loading watchlist…
      </Card>
    );
  }

  if (loadError) {
    return (
      <Card
        tone="subtle"
        className="p-8 text-center text-sm text-content-muted"
      >
        Your watchlist could not be loaded.
      </Card>
    );
  }

  if (watchlist.length === 0) {
    return (
      <Card
        tone="subtle"
        className="p-8 text-center text-sm text-content-muted"
      >
        No tickers yet. Search above to start watching one.
      </Card>
    );
  }

  return (
    <Card className="overflow-hidden">
      <div className="hidden grid-cols-[1.2fr_0.85fr_0.85fr_0.95fr_0.8fr_2rem] gap-3 border-b border-border bg-surface-subtle px-5 py-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-content-muted md:grid">
        <span>Ticker</span>
        <span className="text-right">Price</span>
        <span className="text-right">Today</span>
        <span className="text-right">Since watch</span>
        <span>Status</span>
        <span className="sr-only">Remove</span>
      </div>
      <div className="divide-y divide-border">
        {watchlistRows(watchlist, jobs).map(({ entry, status, activityAt }) => (
          <div
            key={entry.symbol}
            role="button"
            tabIndex={0}
            onClick={() => onOpen(entry.symbol)}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                onOpen(entry.symbol);
              }
            }}
            className="relative grid cursor-pointer gap-3 px-4 py-4 transition hover:bg-surface-subtle focus-visible:bg-surface-subtle sm:px-5 md:grid-cols-[1.2fr_0.85fr_0.85fr_0.95fr_0.8fr_2rem] md:items-center md:gap-3"
          >
            <div className="flex items-center justify-between gap-3 md:block">
              <div>
                <p className="text-base font-semibold tracking-tight text-content">
                  {entry.symbol}
                </p>
                <p className="mt-0.5 text-xs text-content-muted">
                  {status === "watching"
                    ? `Checked ${timeAgo(entry.last_checked_at)}`
                    : `Updated ${timeAgo(activityAt)}`}
                </p>
              </div>
              <div className="mr-7 md:hidden">
                <Badge tone={STATUS_PRESENTATION[status].tone}>
                  {STATUS_PRESENTATION[status].label}
                </Badge>
              </div>
            </div>
            <div className="flex items-baseline justify-between md:block md:text-right">
              <span className="text-xs text-content-muted md:hidden">
                Price
              </span>
              <p className="text-lg font-semibold text-content">
                {formatPrice(entry.last_close)}
              </p>
            </div>
            <div
              className={`flex items-baseline justify-between text-sm font-semibold md:block md:text-right ${changeToneClass(entry.last_daily_change_pct)}`}
            >
              <span className="text-xs font-normal text-content-muted md:hidden">
                Today
              </span>
              {formatChange(entry.last_daily_change_pct)}
            </div>
            <div
              className={`flex items-baseline justify-between text-sm font-semibold md:block md:text-right ${changeToneClass(entry.last_change_pct)}`}
            >
              <span className="text-xs font-normal text-content-muted md:hidden">
                Since watch
              </span>
              {formatChange(entry.last_change_pct)}
            </div>
            <div className="hidden md:block">
              <Badge tone={STATUS_PRESENTATION[status].tone}>
                {STATUS_PRESENTATION[status].label}
              </Badge>
            </div>
            <div className="absolute right-4 top-4 md:static md:justify-self-end">
              <button
                type="button"
                aria-label={`Remove ${entry.symbol}`}
                onClick={(event) => {
                  event.stopPropagation();
                  void onRemove(entry.symbol);
                }}
                className="rounded-md p-1 text-content-muted transition hover:bg-surface hover:text-danger"
              >
                <svg
                  viewBox="0 0 20 20"
                  aria-hidden="true"
                  className="size-4 stroke-current"
                >
                  <path
                    d="M6 6l8 8M14 6l-8 8"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                  />
                </svg>
              </button>
            </div>
          </div>
        ))}
      </div>
    </Card>
  );
}
