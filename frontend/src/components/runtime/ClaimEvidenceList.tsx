import {
  lazy,
  Suspense,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type RefObject,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";

import { DisclosureSummary } from "./DisclosureSummary";
import { buildEvidenceChartModel } from "./evidenceChartModel";
import {
  evidenceContextLabel,
  evidenceFieldLabel,
  formatEvidenceValue,
  isSourceField,
  sourceHintForReference,
  sourceKind,
  sourceLabel,
} from "./evidencePresentation";

const LazyEvidenceChart = lazy(() =>
  import("./EvidenceChart").then((module) => ({
    default: module.EvidenceChart,
  })),
);
const EVIDENCE_POPOVER_OPEN_EVENT = "alpha-agent:evidence-popover-open";

export interface ClaimEvidenceItem {
  reference: string;
  data?: unknown;
  type?: string;
  sourceHint?: string;
  contextLabel?: string;
  observationEndDate?: string;
  relationship?: "supporting" | "conflicting" | "cited";
  metadata?: Record<string, unknown>;
  unavailableMessage?: string;
}

export interface EvidenceBackedClaim {
  id: string;
  text: string;
  evidence: ClaimEvidenceItem[];
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isScalar(value: unknown): value is string | number | boolean | null {
  return (
    value === null || ["string", "number", "boolean"].includes(typeof value)
  );
}

function isHttpUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:";
  } catch {
    return false;
  }
}

function ScalarValue({
  value,
  fieldName = "value",
}: {
  value: string | number | boolean | null;
  fieldName?: string;
}) {
  if (value === null)
    return <span className="text-content-subtle">Not provided</span>;
  if (typeof value === "string" && isHttpUrl(value)) {
    return (
      <a
        href={value}
        target="_blank"
        rel="noreferrer"
        className="break-all font-medium text-primary underline decoration-primary-border underline-offset-2 hover:decoration-primary"
      >
        {value}
      </a>
    );
  }
  return (
    <span className="whitespace-pre-wrap break-words tabular-nums">
      {formatEvidenceValue(fieldName, value)}
    </span>
  );
}

function FlatRecordTable({ rows }: { rows: Record<string, unknown>[] }) {
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))];
  return (
    <div className="max-h-64 overflow-auto rounded-md border border-border">
      <table className="w-full min-w-max text-left text-xs">
        <thead className="sticky top-0 bg-surface-subtle text-content-muted">
          <tr>
            {columns.map((column) => (
              <th key={column} className="px-3 py-2 font-semibold">
                {evidenceFieldLabel(column)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {columns.map((column) => (
                <td
                  key={column}
                  className="max-w-80 px-3 py-2 align-top text-content-secondary"
                >
                  <ScalarValue
                    fieldName={column}
                    value={
                      (row[column] ?? null) as string | number | boolean | null
                    }
                  />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function EvidenceValue({
  value,
  depth = 0,
  fieldName = "value",
}: {
  value: unknown;
  depth?: number;
  fieldName?: string;
}): ReactNode {
  if (isScalar(value))
    return <ScalarValue fieldName={fieldName} value={value} />;

  if (Array.isArray(value)) {
    if (value.length === 0)
      return <span className="text-content-subtle">No values reported.</span>;
    if (value.every(isScalar)) {
      return (
        <ul className="list-disc space-y-1.5 pl-4 marker:text-content-subtle">
          {value.map((item, index) => (
            <li key={index}>
              <ScalarValue fieldName={fieldName} value={item} />
            </li>
          ))}
        </ul>
      );
    }
    if (
      value.every(isRecord) &&
      value.every((row) => Object.values(row).every(isScalar))
    ) {
      return <FlatRecordTable rows={value} />;
    }
    return (
      <div className="space-y-3">
        {value.map((item, index) => (
          <section key={index} className="border-l border-border pl-3">
            <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-content-muted">
              Item {index + 1}
            </p>
            <EvidenceValue
              value={item}
              depth={depth + 1}
              fieldName={fieldName}
            />
          </section>
        ))}
      </div>
    );
  }

  if (!isRecord(value))
    return (
      <span className="text-content-subtle">Unsupported evidence value.</span>
    );
  const entries = Object.entries(value);
  if (entries.length === 0)
    return (
      <span className="text-content-subtle">
        No additional details were retained.
      </span>
    );

  return (
    <dl
      className={`divide-y divide-border ${depth > 0 ? "mt-2 border-t border-border" : ""}`}
    >
      {entries.map(([key, item]) => {
        const isQuote =
          /quote|excerpt|snippet/i.test(key) && typeof item === "string";
        return (
          <div
            key={key}
            className="grid gap-1 py-2.5 sm:grid-cols-[minmax(7rem,0.8fr)_minmax(0,1.5fr)] sm:gap-4"
          >
            <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
              {evidenceFieldLabel(key)}
            </dt>
            <dd
              className={`min-w-0 text-xs leading-5 text-content-secondary ${isQuote ? "border-l-2 border-primary-border pl-3 italic" : ""}`}
            >
              <EvidenceValue value={item} depth={depth + 1} fieldName={key} />
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function comparisonDelta(
  entries: Array<[string, string | number | boolean | null]>,
) {
  const numeric = new Map<string, number>();
  for (const [key, value] of entries) {
    if (typeof value === "number") numeric.set(key, value);
  }
  const pair = (
    leftPattern: RegExp,
    rightPattern: RegExp,
    label: string,
    unit = "",
  ) => {
    const left = [...numeric.entries()].find(([key]) => leftPattern.test(key));
    const right = [...numeric.entries()].find(([key]) =>
      rightPattern.test(key),
    );
    if (!left || !right) return null;
    const delta = right[1] - left[1];
    const formatted =
      unit === "pp"
        ? `${delta >= 0 ? "+" : ""}${delta.toFixed(2)} pp`
        : `${delta >= 0 ? "+" : ""}${new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(delta)}${unit}`;
    return [label, formatted] as const;
  };
  return (
    pair(
      /_ttm_pct$/,
      /_latest_q_pct$/,
      "Change (latest quarter vs. TTM)",
      "pp",
    ) ??
    pair(/^trailing_/, /^forward_/, "Change (forward vs. trailing)") ??
    pair(/_previous$/, /_current$/, "Change (current vs. previous)")
  );
}

function EvidenceMetricSummary({ value }: { value: Record<string, unknown> }) {
  const entries = Object.entries(value)
    .filter(([key, item]) => !isSourceField(key) && isScalar(item))
    .map(
      ([key, item]) =>
        [key, item] as [string, string | number | boolean | null],
    );
  const delta = comparisonDelta(entries);
  if (entries.length === 0) return <EvidenceValue value={value} />;

  return (
    <dl className="divide-y divide-border">
      {entries.map(([key, item]) => (
        <div
          key={key}
          className="grid gap-1 py-2.5 sm:grid-cols-[minmax(8rem,0.9fr)_minmax(0,1.1fr)] sm:gap-4"
        >
          <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
            {evidenceFieldLabel(key)}
          </dt>
          <dd className="text-sm font-medium text-content">
            <ScalarValue fieldName={key} value={item} />
          </dd>
        </div>
      ))}
      {delta ? (
        <div className="grid gap-1 py-2.5 sm:grid-cols-[minmax(8rem,0.9fr)_minmax(0,1.1fr)] sm:gap-4">
          <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
            {delta[0]}
          </dt>
          <dd className="text-sm font-medium text-content tabular-nums">
            {delta[1]}
          </dd>
        </div>
      ) : null}
    </dl>
  );
}

function EvidencePresentation({
  value,
  type,
  reference,
}: {
  value: unknown;
  type?: string;
  reference: string;
}) {
  const chart = useMemo(
    () => buildEvidenceChartModel(value, type, reference),
    [reference, type, value],
  );

  if (type === "metric_card" && isScalar(value)) {
    return (
      <div className="py-1">
        <p className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
          Observed value
        </p>
        <div className="mt-1 text-xl font-semibold tracking-tight text-content">
          <ScalarValue fieldName={reference} value={value} />
        </div>
      </div>
    );
  }

  if (!chart)
    return isRecord(value) ? (
      <EvidenceMetricSummary value={value} />
    ) : (
      <EvidenceValue value={value} />
    );

  return (
    <div className="space-y-3">
      <Suspense
        fallback={
          <div className="h-56 animate-pulse rounded-md bg-surface-subtle" />
        }
      >
        <LazyEvidenceChart model={chart} />
      </Suspense>
      <details className="group border-t border-border pt-2">
        <DisclosureSummary className="py-1.5">
          <span className="text-xs font-semibold text-content-secondary">
            View underlying values
          </span>
        </DisclosureSummary>
        <div className="pt-2">
          <EvidenceValue value={value} />
        </div>
      </details>
    </div>
  );
}

function relationshipLabel(
  relationship: ClaimEvidenceItem["relationship"],
): string | null {
  if (relationship === "supporting") return "Supports this claim";
  if (relationship === "conflicting") return "Challenges this claim";
  return null;
}

function chipLabel(evidence: ClaimEvidenceItem[]): string {
  return sourceLabel(
    evidence[0].data,
    evidence[0].sourceHint ?? sourceHintForReference(evidence[0].reference),
  );
}

function Chevron({ direction }: { direction: "previous" | "next" }) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      className="size-4"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={direction === "previous" ? "m12 4-6 6 6 6" : "m8 4 6 6-6 6"} />
    </svg>
  );
}

function EvidenceIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      className="size-2.5"
      aria-hidden="true"
    >
      <path
        d="M8 1.75 12.75 3.6v3.2c0 3-1.95 5.63-4.75 6.75C5.2 12.43 3.25 9.8 3.25 6.8V3.6L8 1.75Z"
        stroke="currentColor"
        strokeWidth="1.25"
        strokeLinejoin="round"
      />
      <path
        d="m5.7 7.7 1.45 1.45 3.15-3.15"
        stroke="currentColor"
        strokeWidth="1.25"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function EvidenceDetail({
  item,
  variant = "popover",
}: {
  item: ClaimEvidenceItem;
  variant?: "popover" | "inline";
}) {
  const relationship = relationshipLabel(item.relationship);
  const label = sourceLabel(
    item.data,
    item.sourceHint ?? sourceHintForReference(item.reference),
  );
  const context =
    item.contextLabel ?? evidenceContextLabel(item.reference, item.type);
  const relationshipClass =
    item.relationship === "supporting"
      ? "bg-success-soft text-success"
      : "bg-warning-soft text-warning";
  const showHeader = variant === "popover";

  return (
    <div className={variant === "popover" ? "max-h-[min(28rem,calc(100vh-12rem))] overflow-y-auto px-4 py-3 text-xs leading-5 text-content-secondary sm:px-5" : "px-3.5 py-3.5 text-xs leading-5 text-content-secondary sm:px-4"}>
      {showHeader ? (
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-sm font-semibold text-content">{label}</p>
            <p className="mt-0.5 text-xs text-content-muted">{context}</p>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-1.5">
            {relationship ? <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${relationshipClass}`}>{relationship}</span> : null}
            {item.observationEndDate ? <span className="text-[10px] text-content-muted">Data through {item.observationEndDate}</span> : null}
          </div>
        </div>
      ) : null}
      <div className={showHeader ? "mt-3 border-t border-border pt-1" : ""}>
        {item.data === undefined ? (
          <p className="py-2 text-content-muted">
            {item.unavailableMessage ??
              "This reference is valid, but its structured evidence payload is not available."}
          </p>
        ) : (
          <EvidencePresentation
            value={item.data}
            type={item.type}
            reference={item.reference}
          />
        )}
      </div>
      {item.metadata && Object.keys(item.metadata).length > 0 ? (
        <details className="group mt-3 border-t border-border pt-2">
          <DisclosureSummary className="py-1.5">
            <span className="text-xs font-semibold text-content-secondary">
              Additional metadata
            </span>
          </DisclosureSummary>
          <div className="pt-2">
            <EvidenceValue value={item.metadata} />
          </div>
        </details>
      ) : null}
    </div>
  );
}

interface EvidencePopoverProps {
  evidence: ClaimEvidenceItem[];
  selectedIndex: number;
  triggerRef: RefObject<HTMLButtonElement | null>;
  popoverRef: RefObject<HTMLDivElement | null>;
  popoverId: string;
  onPointerEnter: () => void;
  onPointerLeave: () => void;
  onSelectIndex: (index: number) => void;
}

function EvidencePopover({
  evidence,
  selectedIndex,
  triggerRef,
  popoverRef,
  popoverId,
  onPointerEnter,
  onPointerLeave,
  onSelectIndex,
}: EvidencePopoverProps) {
  const [style, setStyle] = useState<CSSProperties>({});
  const [mobile, setMobile] = useState(false);

  useEffect(() => {
    const updatePosition = () => {
      const trigger = triggerRef.current;
      if (!trigger) return;
      const compact = window.innerWidth < 640;
      setMobile(compact);
      if (compact) return;

      const rect = trigger.getBoundingClientRect();
      const width = Math.min(512, window.innerWidth - 24);
      const left = Math.min(
        Math.max(12, rect.left),
        window.innerWidth - width - 12,
      );
      const preferAbove =
        rect.bottom + 352 > window.innerHeight && rect.top > 352;
      setStyle(
        preferAbove
          ? {
              bottom: `${window.innerHeight - rect.top + 8}px`,
              left: `${left}px`,
              width: `${width}px`,
            }
          : {
              top: `${rect.bottom + 8}px`,
              left: `${left}px`,
              width: `${width}px`,
            },
      );
    };

    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [triggerRef]);

  const item = evidence[selectedIndex];
  const allExternal = evidence.every(
    (entry) =>
      sourceKind(
        sourceLabel(
          entry.data,
          entry.sourceHint ?? sourceHintForReference(entry.reference),
        ),
      ) === "external",
  );
  const referenceNoun = allExternal ? "source" : "reference";
  const content = (
    <>
      {mobile ? (
        <div className="fixed inset-0 z-30 bg-content/20" aria-hidden="true" />
      ) : null}
      <section
        ref={popoverRef}
        id={popoverId}
        role="dialog"
        aria-label="Evidence details"
        onPointerEnter={onPointerEnter}
        onPointerLeave={onPointerLeave}
        onFocus={onPointerEnter}
        className={`fixed z-40 overflow-hidden border border-border-strong bg-surface shadow-popover ${mobile ? "inset-x-3 bottom-3 max-h-[min(44rem,calc(100vh-1.5rem))] rounded-2xl" : "rounded-xl"}`}
        style={mobile ? undefined : style}
      >
        {evidence.length > 1 ? (
          <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-2.5 sm:px-5">
            <div className="flex items-center gap-1 text-content-muted">
              <button
                type="button"
                onClick={() => onSelectIndex(selectedIndex - 1)}
                disabled={selectedIndex === 0}
                aria-label="Previous evidence"
                className="rounded p-1 hover:bg-surface-subtle disabled:cursor-not-allowed disabled:opacity-35 focus-visible:outline-2 focus-visible:outline-focus"
              >
                <Chevron direction="previous" />
              </button>
              <span className="min-w-10 text-center text-sm tabular-nums">
                {selectedIndex + 1}/{evidence.length}
              </span>
              <button
                type="button"
                onClick={() => onSelectIndex(selectedIndex + 1)}
                disabled={selectedIndex === evidence.length - 1}
                aria-label="Next evidence"
                className="rounded p-1 hover:bg-surface-subtle disabled:cursor-not-allowed disabled:opacity-35 focus-visible:outline-2 focus-visible:outline-focus"
              >
                <Chevron direction="next" />
              </button>
            </div>
            <span className="text-xs text-content-muted">
              {evidence.length} {referenceNoun}
              {evidence.length === 1 ? "" : "s"}
            </span>
          </header>
        ) : null}
        <EvidenceDetail item={item} />
      </section>
    </>
  );

  return createPortal(content, document.body);
}

function EvidenceChip({ evidence }: { evidence: ClaimEvidenceItem[] }) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const closeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const openTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const popoverId = useId();
  const unavailable = evidence.some((item) => item.data === undefined);

  const clearCloseTimer = () => {
    if (closeTimer.current) window.clearTimeout(closeTimer.current);
    closeTimer.current = null;
  };
  const clearOpenTimer = () => {
    if (openTimer.current) window.clearTimeout(openTimer.current);
    openTimer.current = null;
  };
  const close = (returnFocus = false) => {
    clearOpenTimer();
    clearCloseTimer();
    setOpen(false);
    setPinned(false);
    if (returnFocus) triggerRef.current?.focus();
  };
  const scheduleOpen = () => {
    clearCloseTimer();
    if (open || openTimer.current) return;
    openTimer.current = window.setTimeout(() => {
      openTimer.current = null;
      setOpen(true);
      window.dispatchEvent(
        new CustomEvent(EVIDENCE_POPOVER_OPEN_EVENT, { detail: popoverId }),
      );
    }, 150);
  };
  const scheduleClose = () => {
    clearOpenTimer();
    clearCloseTimer();
    if (pinned) return;
    closeTimer.current = window.setTimeout(() => close(), 200);
  };

  useEffect(
    () => () => {
      if (closeTimer.current) window.clearTimeout(closeTimer.current);
      if (openTimer.current) window.clearTimeout(openTimer.current);
    },
    [],
  );

  useEffect(() => {
    const closeOtherPopover = (event: Event) => {
      if ((event as CustomEvent<string>).detail === popoverId) return;
      setOpen(false);
      setPinned(false);
    };
    window.addEventListener(EVIDENCE_POPOVER_OPEN_EVENT, closeOtherPopover);
    return () =>
      window.removeEventListener(
        EVIDENCE_POPOVER_OPEN_EVENT,
        closeOtherPopover,
      );
  }, [popoverId]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (
        !triggerRef.current?.contains(target) &&
        !popoverRef.current?.contains(target)
      ) {
        setOpen(false);
        setPinned(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        setPinned(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const label = chipLabel(evidence);
  return (
    <span className="inline-flex align-baseline">
      <button
        ref={triggerRef}
        type="button"
        aria-expanded={open}
        aria-controls={open ? popoverId : undefined}
        aria-haspopup="dialog"
        onPointerEnter={scheduleOpen}
        onPointerLeave={scheduleClose}
        onFocus={scheduleOpen}
        onBlur={scheduleClose}
        onClick={() => {
          clearOpenTimer();
          clearCloseTimer();
          if (open && pinned) {
            close();
            return;
          }
          setSelectedIndex(0);
          setOpen(true);
          setPinned(true);
          window.dispatchEvent(
            new CustomEvent(EVIDENCE_POPOVER_OPEN_EVENT, { detail: popoverId }),
          );
        }}
        className="ml-1 inline-flex h-4 max-w-28 items-center gap-0.5 rounded bg-surface-subtle/80 px-1 align-middle !text-[8px] font-medium !leading-none text-content-muted transition-colors hover:bg-surface-subtle hover:text-content-secondary active:bg-border focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
      >
        {unavailable ? (
          <span
            className="size-1 shrink-0 rounded-full bg-warning"
            aria-hidden="true"
          />
        ) : (
          <span className="shrink-0 text-content-subtle">
            <EvidenceIcon />
          </span>
        )}
        <span className="truncate font-mono">{label}</span>
        {evidence.length > 1 ? (
          <span className="shrink-0 text-content-subtle">
            +{evidence.length - 1}
          </span>
        ) : null}
        {unavailable ? (
          <span className="sr-only">Evidence unavailable</span>
        ) : null}
      </button>
      {open ? (
        <EvidencePopover
          evidence={evidence}
          selectedIndex={selectedIndex}
          triggerRef={triggerRef}
          popoverRef={popoverRef}
          popoverId={popoverId}
          onPointerEnter={clearCloseTimer}
          onPointerLeave={scheduleClose}
          onSelectIndex={setSelectedIndex}
        />
      ) : null}
    </span>
  );
}

export function ClaimEvidenceDisclosure({
  evidence,
  emptyMessage = "No evidence references were attached to this claim.",
}: {
  evidence: ClaimEvidenceItem[];
  emptyMessage?: string;
}) {
  if (evidence.length === 0)
    return (
      <span className="ml-1 text-xs font-normal leading-5 text-content-muted">
        {emptyMessage}
      </span>
    );
  return <EvidenceChip evidence={evidence} />;
}

export function ClaimEvidenceList({
  claims,
  emptyMessage = "No claims were reported.",
  showEvidence = true,
}: {
  claims: EvidenceBackedClaim[];
  emptyMessage?: string;
  showEvidence?: boolean;
}) {
  if (claims.length === 0)
    return (
      <p className="text-sm leading-6 text-content-muted">{emptyMessage}</p>
    );

  return (
    <ol className="space-y-5">
      {claims.map((claim, index) => (
        <li
          key={claim.id}
          className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-3"
        >
          <span
            aria-hidden="true"
            className="text-[10px] font-semibold leading-6 tabular-nums tracking-wide text-content-subtle"
          >
            {String(index + 1).padStart(2, "0")}
          </span>
          <p className="min-w-0 whitespace-pre-wrap break-words text-sm font-medium leading-6 text-content">
            {claim.text}
            {showEvidence ? <ClaimEvidenceDisclosure evidence={claim.evidence} /> : null}
          </p>
        </li>
      ))}
    </ol>
  );
}
