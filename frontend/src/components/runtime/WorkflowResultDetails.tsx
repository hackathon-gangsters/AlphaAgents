import { useState, type ReactNode } from "react";
import type {
  AnalystBundleResult,
  AnalystOutput,
  BacktestMetrics,
  CandidateThesis,
  DiscoveryCandidateResult,
  DiscoveryResult,
  DiscoveryRunSummary,
  InvestigatorReport,
  JobResultEnvelope,
  ProgressiveFinalistValidation,
  ProgressiveValidationExperiment,
  ResearchCampaignResult,
  ResearchTeamInput,
  ScalarParameter,
  SelectionDiagnostics,
  StrategyPreflightReport,
  StrategyFamilySpec,
  StrategyParameterSet,
  StrategyResearchResult,
  StrategySelection,
  ThesisResearchResult,
  ValidationRunResult,
  ValidationVerdict,
} from "@/api/runtimeTypes";
import type {
  WorkflowAgent,
  WorkflowEvidenceRecord,
  WorkflowEvidenceStatus,
  WorkflowStageArtifact,
} from "@/api/runtimeWorkflowTypes";
import {
  ClaimEvidenceDisclosure,
  ClaimEvidenceList,
  type ClaimEvidenceItem,
} from "./ClaimEvidenceList";
import { DisclosureSummary } from "./DisclosureSummary";
import { ResultDisclosureCard } from "./ResultDisclosureCard";
import { sourceHintForReference } from "./evidencePresentation";
import { ResearchCampaignReport } from "./reports/ResearchCampaignReport";
import { ParameterTable, TextList } from "./reports/ReportPrimitives";
import {
  ValidationExperimentCard,
  ValidationInvestigatorCard,
  ValidationReportCard,
  ValidationVerdictCard,
} from "./reports/ValidationReport";

function ResultSection({
  title,
  children,
  className = "",
}: {
  title: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={className || "space-y-4"}>
      <h3 className="text-sm font-semibold text-content">{title}</h3>
      {children}
    </section>
  );
}

function EmptyResult({ children }: { children: string }) {
  return <p className="text-sm leading-6 text-content-muted">{children}</p>;
}

function analystDisplayName(value: string): string {
  return value
    .trim()
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (character) => character.toUpperCase());
}

function ResearchBrief({ brief }: { brief: ResearchTeamInput }) {
  const findingCount = brief.analyst_reports.reduce(
    (count, report) => count + report.findings.length,
    0,
  );
  const referencedEvidence = new Set(
    brief.analyst_reports.flatMap((report) =>
      report.findings.map((finding) => finding.evidence_id),
    ),
  );
  const evidenceById = new Map(
    brief.evidence.map((evidence) => [evidence.evidence_id, evidence]),
  );
  const additionalEvidence = brief.evidence.filter(
    (evidence) => !referencedEvidence.has(evidence.evidence_id),
  );
  const evidenceItemForBrief = (evidenceId: string): ClaimEvidenceItem => {
    const evidence = evidenceById.get(evidenceId);
    return {
      reference: evidenceId,
      data: evidence?.data,
      observationEndDate: evidence?.observation_end_date,
      relationship: "cited",
      unavailableMessage: evidence
        ? undefined
        : "This finding cites an evidence record that was not retained in the research brief.",
    };
  };

  return (
    <section className="space-y-8">
      <header className="border-b border-border pb-6">
        <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-primary">
          Analyst brief
        </p>
        <h2 className="mt-2 max-w-3xl text-xl font-semibold leading-8 tracking-tight text-content sm:text-2xl">
          {brief.research_question}
        </h2>
        <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-content-muted">
          <span>{brief.analyst_reports.length} specialists</span>
          <span aria-hidden="true">·</span>
          <span>
            {findingCount} evidence-backed{" "}
            {findingCount === 1 ? "finding" : "findings"}
          </span>
          <span aria-hidden="true">·</span>
          <span>
            {brief.evidence.length} supporting{" "}
            {brief.evidence.length === 1 ? "record" : "records"}
          </span>
        </div>
      </header>

      <section>
        <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border pb-3">
          <h3 className="text-base font-semibold text-content">Key findings</h3>
          <p className="text-xs tabular-nums text-content-muted">
            {findingCount} total
          </p>
        </div>
        {brief.analyst_reports.length === 0 ? (
          <EmptyResult>
            No analyst reports were included in this brief.
          </EmptyResult>
        ) : null}
        {brief.analyst_reports.map((report) => (
          <article
            key={report.analyst}
            className="min-w-0 border-b border-border py-5 last:border-b-0 last:pb-0"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h4 className="text-sm font-semibold text-content">
                {analystDisplayName(report.analyst)}
              </h4>
              <span className="text-xs tabular-nums text-content-muted">
                {report.findings.length}{" "}
                {report.findings.length === 1 ? "finding" : "findings"}
              </span>
            </div>

            <div className="mt-3">
              {report.findings.length === 0 ? (
                <EmptyResult>
                  No evidence-backed findings were reported by this analyst.
                </EmptyResult>
              ) : (
                <ClaimEvidenceList
                  claims={report.findings.map((finding, index) => ({
                    id: `${report.analyst}-${finding.evidence_id}-${index}`,
                    text: finding.claim,
                    evidence: [evidenceItemForBrief(finding.evidence_id)],
                  }))}
                />
              )}
            </div>
          </article>
        ))}
      </section>

      {additionalEvidence.length > 0 ? (
        <details className="group border-t border-border pt-4">
          <DisclosureSummary className="py-1.5">
            <span className="text-xs font-semibold text-content-secondary">
              {additionalEvidence.length} uncited supporting{" "}
              {additionalEvidence.length === 1 ? "record" : "records"}
            </span>
          </DisclosureSummary>
          <div className="mt-3 divide-y divide-border rounded-lg border border-border px-3">
            {additionalEvidence.map((evidence) => (
              <p
                key={evidence.evidence_id}
                className="py-3 text-xs text-content-secondary"
              >
                Supporting record
                <ClaimEvidenceDisclosure
                  evidence={[evidenceItemForBrief(evidence.evidence_id)]}
                />
              </p>
            ))}
          </div>
        </details>
      ) : null}
    </section>
  );
}

export function StageSummary({ agent }: { agent: WorkflowAgent }) {
  if (agent.team === "handoff" && agent.handoffPayload) {
    return <ResearchBrief brief={agent.handoffPayload} />;
  }

  return (
    <ResultSection title="Stage result" className="space-y-3">
      <p className="whitespace-pre-wrap text-sm leading-6 text-content-secondary">
        {agent.summary ?? "No stage-level summary was retained."}
      </p>
      {agent.team === "analyst" && !agent.analystReport ? (
        <p className="text-xs leading-5 text-content-muted">
          No structured Analyst output was found in the currently loaded trace.
        </p>
      ) : null}
      {agent.team === "handoff" && agent.status === "completed" ? (
        <p className="text-xs leading-5 text-content-muted">
          The adapted Research input was not found in the currently loaded
          trace.
        </p>
      ) : null}
    </ResultSection>
  );
}

function analystKey(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/_analyst$/, "")
    .replace(/_research$/, "");
}

function missingEvidenceMessage(
  status: WorkflowEvidenceStatus,
  error: string | null,
): string {
  if (status === "loading")
    return "Evidence is still being collected for this run.";
  if (status === "error") {
    return error
      ? `Stored evidence could not be loaded: ${error}`
      : "Stored evidence could not be loaded for this run.";
  }
  return "No stored payload was returned for this reference. This can happen for an older run or when evidence collection was unavailable.";
}

function evidenceItem(
  reference: string,
  evidence: WorkflowEvidenceRecord[],
  relationship: ClaimEvidenceItem["relationship"] = "cited",
  status: WorkflowEvidenceStatus = "ready",
  error: string | null = null,
): ClaimEvidenceItem {
  const record = evidence.find((item) => item.evidenceId === reference);
  return {
    reference,
    data: record?.data,
    type: record ? "stored evidence" : undefined,
    sourceHint: sourceHintForReference(reference),
    observationEndDate: record?.observationEndDate,
    relationship,
    unavailableMessage: record
      ? undefined
      : missingEvidenceMessage(status, error),
  };
}

function analystEvidenceItem(
  finding: AnalystOutput["findings"][number],
  evidence: WorkflowEvidenceRecord[],
  status: WorkflowEvidenceStatus,
  error: string | null,
): ClaimEvidenceItem {
  const item = evidenceItem(
    finding.evidence_id,
    evidence,
    "cited",
    status,
    error,
  );
  if (!item.data || Array.isArray(item.data) || typeof item.data !== "object")
    return item;

  const entries = Object.entries(item.data).filter(
    ([key, value]) => key !== "claim" || value !== finding.claim,
  );
  if (entries.length === 0) {
    return {
      ...item,
      data: undefined,
      unavailableMessage:
        "The evidence record was retrieved, but it contains only the claim text and no supporting source payload.",
    };
  }
  return { ...item, data: Object.fromEntries(entries) };
}

export function AnalystReportCard({
  reports,
  evidence = [],
  evidenceStatus = "ready",
  evidenceError = null,
}: {
  reports: AnalystOutput[];
  evidence?: WorkflowEvidenceRecord[];
  evidenceStatus?: WorkflowEvidenceStatus;
  evidenceError?: string | null;
}) {
  const evidenceLabel =
    evidenceStatus === "loading"
      ? "Loading stored evidence…"
      : evidenceStatus === "error"
        ? "Stored evidence unavailable"
        : null;
  const hasMultipleReports = reports.length > 1;

  return (
    <section className="space-y-6">
      {reports.length === 0 ? (
        <EmptyResult>
          No structured Analyst report is attached to this stage.
        </EmptyResult>
      ) : null}
      {reports.map((report) => (
        <article
          key={report.analyst}
          className={hasMultipleReports ? "space-y-3" : ""}
        >
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-content">
              {hasMultipleReports
                ? report.analyst.replaceAll("_", " ")
                : "Key findings"}
            </h3>
            <span
              className={`text-xs ${evidenceStatus === "error" ? "text-warning" : "text-content-muted"}`}
            >
              {evidenceLabel ??
                `${report.findings.length} ${report.findings.length === 1 ? "finding" : "findings"}`}
            </span>
          </div>
          <ClaimEvidenceList
            claims={report.findings.map((finding) => ({
              id: finding.evidence_id,
              text: finding.claim,
              evidence: [
                analystEvidenceItem(
                  finding,
                  evidence,
                  evidenceStatus,
                  evidenceError,
                ),
              ],
            }))}
            emptyMessage="No evidence findings were returned."
          />
        </article>
      ))}
    </section>
  );
}

function AnalystReport({
  bundle,
  agent,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  bundle: AnalystBundleResult;
  agent: WorkflowAgent;
  evidence: WorkflowEvidenceRecord[];
  evidenceStatus: WorkflowEvidenceStatus;
  evidenceError: string | null;
}) {
  const key = analystKey(agent.stage);
  const reports =
    agent.team === "analyst" && agent.stage !== "analyst_selection"
      ? bundle.analyst_reports.filter(
          (report) => analystKey(report.analyst) === key,
        )
      : bundle.analyst_reports;

  return (
    <AnalystReportCard
      reports={reports}
      evidence={evidence}
      evidenceStatus={evidenceStatus}
      evidenceError={evidenceError}
    />
  );
}

function ValidationStageDetails({
  result,
  agent,
}: {
  result: ValidationRunResult;
  agent: WorkflowAgent;
}) {
  const experimentProgress = agent.artifact?.kind === "validation_experiment"
    ? (agent.artifact.payload as ProgressiveValidationExperiment)
    : undefined;
  if (
    agent.stage === "performance_investigator" ||
    agent.id.includes("validation_performance")
  ) {
    return (
      <ValidationInvestigatorCard result={result} investigator="performance" />
    );
  }
  if (
    agent.stage === "risk_investigator" ||
    agent.id.includes("validation_risk")
  ) {
    return <ValidationInvestigatorCard result={result} investigator="risk" />;
  }
  if (
    agent.stage === "robustness_investigator" ||
    agent.id.includes("validation_robustness")
  ) {
    return (
      <ValidationInvestigatorCard result={result} investigator="robustness" />
    );
  }
  if (
    agent.stage === "finalist_validation" ||
    agent.id.includes("validation_experiment")
  ) {
    return (
      <ValidationExperimentCard
        result={result}
        progress={experimentProgress}
      />
    );
  }
  if (agent.stage === "verdict" || agent.id.includes("validation_verdict")) {
    return <ValidationVerdictCard result={result} />;
  }
  return <ValidationReportCard result={result} />;
}

function ThesisDetails({
  theses,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  theses: CandidateThesis[];
  evidence: WorkflowEvidenceRecord[];
  evidenceStatus: WorkflowEvidenceStatus;
  evidenceError: string | null;
}) {
  return (
    <ResultSection title="Research theses">
      <div className="divide-y divide-border">
        {theses.length === 0 ? (
          <EmptyResult>No thesis passed the evidence boundary.</EmptyResult>
        ) : null}
        {theses.map((thesis) => (
          <article key={thesis.thesis_id} className="py-5 first:pt-0 last:pb-0">
            <h4 className="text-sm font-semibold leading-6 text-content">
              {thesis.claim}
            </h4>
            <div className="mt-3 text-sm leading-6 text-content-secondary">
              <section>
                <h5 className="text-xs font-semibold text-content-secondary">
                  Support
                </h5>
                <p className="mt-1">{thesis.mechanism}</p>
              </section>
              <p className="mt-1.5">
                {thesis.rationale}
                <ClaimEvidenceDisclosure
                  evidence={[
                    ...thesis.supporting_evidence.map((reference) =>
                      evidenceItem(
                        reference,
                        evidence,
                        "supporting",
                        evidenceStatus,
                        evidenceError,
                      ),
                    ),
                    ...thesis.conflicting_evidence.map((reference) =>
                      evidenceItem(
                        reference,
                        evidence,
                        "conflicting",
                        evidenceStatus,
                        evidenceError,
                      ),
                    ),
                  ]}
                />
              </p>
            </div>
            <ResultDisclosureCard
              title="Risk triggers"
              icon="risk"
              className="mt-4"
            >
              <TextList items={thesis.falsification_criteria} />
            </ResultDisclosureCard>
          </article>
        ))}
      </div>
    </ResultSection>
  );
}

const PARAMETER_VARIANTS = ["low", "base", "high"] as const;

type ParameterVariant = (typeof PARAMETER_VARIANTS)[number];

function displayVariant(variant: string): string {
  return `${variant.slice(0, 1).toUpperCase()}${variant.slice(1)}`;
}

function parameterValue(parameter: ScalarParameter | undefined): string {
  if (!parameter) return "—";
  return `${String(parameter.value)}${parameter.unit ? ` ${parameter.unit}` : ""}`;
}

function parameterSignature(parameter: ScalarParameter | undefined): string {
  if (!parameter) return "missing";
  return `${typeof parameter.value}:${String(parameter.value)}:${parameter.unit ?? ""}`;
}

function changedParameterEntries(
  parameterSets: StrategyParameterSet[],
): Array<[string, Record<ParameterVariant, ScalarParameter | undefined>]> {
  const byVariant = new Map(
    parameterSets.map((set) => [set.parameter_set_id, set.parameters]),
  );
  const names = new Set(
    parameterSets.flatMap((set) => Object.keys(set.parameters)),
  );
  return [...names].sort().flatMap((name) => {
    const values = Object.fromEntries(
      PARAMETER_VARIANTS.map((variant) => [
        variant,
        byVariant.get(variant)?.[name],
      ]),
    ) as Record<ParameterVariant, ScalarParameter | undefined>;
    const signatures = new Set(
      PARAMETER_VARIANTS.map((variant) => parameterSignature(values[variant])),
    );
    return signatures.size > 1 ? [[name, values]] : [];
  });
}

function sharedParameters(
  parameterSets: StrategyParameterSet[],
): Record<string, ScalarParameter> {
  const byVariant = new Map(
    parameterSets.map((set) => [set.parameter_set_id, set.parameters]),
  );
  const names = new Set(
    parameterSets.flatMap((set) => Object.keys(set.parameters)),
  );
  return Object.fromEntries(
    [...names].flatMap((name) => {
      const values = PARAMETER_VARIANTS.map(
        (variant) => byVariant.get(variant)?.[name],
      );
      const signatures = new Set(values.map(parameterSignature));
      return signatures.size === 1 && values[0] ? [[name, values[0]]] : [];
    }),
  );
}

function ParameterComparison({
  parameterSets,
}: {
  parameterSets: StrategyParameterSet[];
}) {
  const changed = changedParameterEntries(parameterSets);
  const variants = PARAMETER_VARIANTS.map((variant) =>
    parameterSets.find((set) => set.parameter_set_id === variant),
  );

  if (changed.length === 0) {
    return (
      <p className="mt-4 text-sm leading-6 text-content-muted">
        All parameter values are shared across the low, base, and high
        configurations.
      </p>
    );
  }

  return (
    <section className="mt-4">
      <h5 className="text-xs font-semibold text-content-secondary">
        Parameter differences
      </h5>
      <div className="mt-3 hidden overflow-hidden rounded-lg border border-border sm:block">
        <table className="w-full table-fixed text-left text-xs">
          <thead className="bg-surface-subtle text-content-muted">
            <tr>
              <th className="w-[34%] px-3 py-2.5 font-semibold">Parameter</th>
              {PARAMETER_VARIANTS.map((variant) => (
                <th key={variant} className="px-3 py-2.5 font-semibold">
                  {displayVariant(variant)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {changed.map(([name, values]) => (
              <tr key={name}>
                <td className="px-3 py-2.5 font-mono text-content-secondary">
                  {name}
                </td>
                {PARAMETER_VARIANTS.map((variant) => (
                  <td key={variant} className="px-3 py-2.5 text-content">
                    {parameterValue(values[variant])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 space-y-2 sm:hidden">
        {PARAMETER_VARIANTS.map((variant) => (
          <section
            key={variant}
            className="rounded-lg border border-border bg-surface-subtle/40 p-3"
          >
            <h6 className="text-xs font-semibold text-content">
              {displayVariant(variant)}
            </h6>
            <dl className="mt-2 space-y-1.5 text-xs">
              {changed.map(([name, values]) => (
                <div
                  key={name}
                  className="flex items-start justify-between gap-3"
                >
                  <dt className="font-mono text-content-muted">{name}</dt>
                  <dd className="text-right font-medium text-content">
                    {parameterValue(values[variant])}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        {variants.map((set, index) => (
          <p
            key={PARAMETER_VARIANTS[index]}
            className="text-xs leading-5 text-content-secondary"
          >
            <span className="font-semibold text-content">
              {displayVariant(PARAMETER_VARIANTS[index])}:{" "}
            </span>
            {set?.rationale ?? "Configuration details were not retained."}
          </p>
        ))}
      </div>
    </section>
  );
}

function familyTitle(
  family: StrategyFamilySpec | undefined,
  fallback: string,
): string {
  return family?.signal_description || fallback;
}

function StrategyFamilyDetails({
  family,
  theses,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  family: StrategyFamilySpec;
  theses: CandidateThesis[];
  evidence: WorkflowEvidenceRecord[];
  evidenceStatus: WorkflowEvidenceStatus;
  evidenceError: string | null;
}) {
  const thesis = theses.find((item) => item.thesis_id === family.thesis_id);
  const references = thesis
    ? [
        ...thesis.supporting_evidence.map((reference) =>
          evidenceItem(
            reference,
            evidence,
            "supporting",
            evidenceStatus,
            evidenceError,
          ),
        ),
        ...thesis.conflicting_evidence.map((reference) =>
          evidenceItem(
            reference,
            evidence,
            "conflicting",
            evidenceStatus,
            evidenceError,
          ),
        ),
      ]
    : [];

  return (
    <article className="rounded-lg border border-border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-semibold leading-6 text-content">
          {family.signal_description}
        </h4>
        <span className="text-xs text-content-muted">
          {family.universe.join(", ")} · {family.benchmark}
        </span>
      </div>
      <p className="mt-2 text-sm leading-6 text-content-secondary">
        {family.rationale}
      </p>
      <ClaimEvidenceDisclosure
        evidence={references}
        emptyMessage="No thesis evidence is linked to this strategy family."
      />
      <ParameterComparison parameterSets={family.parameter_sets} />
      <ResultDisclosureCard
        title="Rules and implementation"
        icon="implementation"
        className="mt-3"
      >
        <div className="space-y-4">
          <dl className="grid gap-3 text-xs sm:grid-cols-2">
            <div>
              <dt className="font-semibold text-content-muted">Entry</dt>
              <dd className="mt-1 leading-5 text-content-secondary">
                {family.entry_rule}
              </dd>
            </div>
            <div>
              <dt className="font-semibold text-content-muted">Exit</dt>
              <dd className="mt-1 leading-5 text-content-secondary">
                {family.exit_rule}
              </dd>
            </div>
          </dl>
          <div>
            <p className="mb-2 text-xs font-semibold text-content-secondary">
              Shared parameters
            </p>
            <ParameterTable
              parameters={sharedParameters(family.parameter_sets)}
            />
          </div>
          <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-content p-3 font-mono text-xs leading-5 text-surface">
            {family.strategy_code}
          </pre>
        </div>
      </ResultDisclosureCard>
    </article>
  );
}

function StrategyDetails({
  families,
  theses,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  families: StrategyFamilySpec[];
  theses: CandidateThesis[];
  evidence: WorkflowEvidenceRecord[];
  evidenceStatus: WorkflowEvidenceStatus;
  evidenceError: string | null;
}) {
  return (
    <ResultSection title="Strategy candidates">
      <div className="space-y-3">
        {families.length === 0 ? (
          <EmptyResult>No strategy family passed preflight.</EmptyResult>
        ) : null}
        {families.map((family) => (
          <StrategyFamilyDetails
            key={family.family_id}
            family={family}
            theses={theses}
            evidence={evidence}
            evidenceStatus={evidenceStatus}
            evidenceError={evidenceError}
          />
        ))}
      </div>
    </ResultSection>
  );
}

const ADVANCED_METRICS: Array<{
  label: string;
  value: (metrics: BacktestMetrics) => string;
}> = [
  { label: "CAGR", value: (metrics) => `${metrics.cagr_pct.toFixed(2)}%` },
  {
    label: "Volatility",
    value: (metrics) => `${metrics.annualized_volatility_pct.toFixed(2)}%`,
  },
  { label: "Sortino", value: (metrics) => metrics.sortino_ratio.toFixed(2) },
  { label: "Calmar", value: (metrics) => metrics.calmar_ratio.toFixed(2) },
  {
    label: "Downside deviation",
    value: (metrics) => `${metrics.downside_deviation_pct.toFixed(2)}%`,
  },
  {
    label: "Worst day",
    value: (metrics) => `${metrics.worst_day_return_pct.toFixed(2)}%`,
  },
  {
    label: "Win rate",
    value: (metrics) => `${metrics.win_rate_pct.toFixed(2)}%`,
  },
  { label: "Profit factor", value: (metrics) => String(metrics.profit_factor) },
  { label: "Trades", value: (metrics) => String(metrics.num_trades) },
  {
    label: "Average holding",
    value: (metrics) => `${metrics.avg_holding_days.toFixed(2)} days`,
  },
];

function difference(value: number, baseline: number | null): string {
  if (baseline === null) return "—";
  const delta = value - baseline;
  return `${delta >= 0 ? "+" : ""}${delta.toFixed(2)} pp`;
}

function ScenarioComparison({
  candidate,
}: {
  candidate: DiscoveryCandidateResult;
}) {
  const runs = [
    { label: "Transaction cost", run: candidate.cost_stress },
    { label: "Execution delay", run: candidate.delay_stress },
  ].flatMap((item) => (item.run ? [{ label: item.label, run: item.run }] : []));
  const baselineReturn = candidate.baseline?.metrics.total_return_pct ?? null;

  return (
    <>
      <div className="hidden overflow-hidden rounded-lg border border-border sm:block">
        <table className="w-full text-left text-xs">
          <thead className="bg-surface-subtle text-content-muted">
            <tr>
              <th className="px-3 py-2.5 font-semibold">Scenario</th>
              <th className="px-3 py-2.5 font-semibold">Total return</th>
              <th className="px-3 py-2.5 font-semibold">Change</th>
              <th className="px-3 py-2.5 font-semibold">Sharpe</th>
              <th className="px-3 py-2.5 font-semibold">Max drawdown</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {runs.map(({ label, run }) => (
              <tr key={label}>
                <th
                  scope="row"
                  className="px-3 py-2.5 font-medium text-content-secondary"
                >
                  {label}
                </th>
                <td className="px-3 py-2.5 font-semibold text-content">
                  {run.metrics.total_return_pct.toFixed(2)}%
                </td>
                <td className="px-3 py-2.5 text-content-secondary">
                  {difference(run.metrics.total_return_pct, baselineReturn)}
                </td>
                <td className="px-3 py-2.5 font-semibold text-content">
                  {run.metrics.sharpe_ratio.toFixed(2)}
                </td>
                <td className="px-3 py-2.5 font-semibold text-content">
                  {run.metrics.max_drawdown_pct.toFixed(2)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="space-y-2 sm:hidden">
        {runs.map(({ label, run }) => (
          <section key={label} className="rounded-lg border border-border p-3">
            <h6 className="text-xs font-semibold text-content-secondary">
              {label}
            </h6>
            <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-2">
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
                  Return
                </dt>
                <dd className="mt-1 text-sm font-semibold text-content">
                  {run.metrics.total_return_pct.toFixed(2)}%
                </dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
                  Change
                </dt>
                <dd className="mt-1 text-sm font-semibold text-content">
                  {difference(run.metrics.total_return_pct, baselineReturn)}
                </dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
                  Sharpe
                </dt>
                <dd className="mt-1 text-sm font-semibold text-content">
                  {run.metrics.sharpe_ratio.toFixed(2)}
                </dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
                  Max drawdown
                </dt>
                <dd className="mt-1 text-sm font-semibold text-content">
                  {run.metrics.max_drawdown_pct.toFixed(2)}%
                </dd>
              </div>
            </dl>
          </section>
        ))}
      </div>
    </>
  );
}

function AdvancedMetrics({
  candidate,
}: {
  candidate: DiscoveryCandidateResult;
}) {
  const runs = [
    { label: "Baseline", run: candidate.baseline },
    { label: "Transaction cost", run: candidate.cost_stress },
    { label: "Execution delay", run: candidate.delay_stress },
  ].flatMap((item) => (item.run ? [{ label: item.label, run: item.run }] : []));

  if (runs.length === 0) return null;
  return (
    <details className="group border-t border-border pt-3">
      <DisclosureSummary className="py-1">
        <span className="text-xs font-semibold text-content-secondary">
          Advanced metrics
        </span>
      </DisclosureSummary>
      <div className="mt-3 hidden overflow-hidden rounded-lg border border-border sm:block">
        <table className="w-full text-left text-xs">
          <thead className="bg-surface-subtle text-content-muted">
            <tr>
              <th className="px-3 py-2.5 font-semibold">Measure</th>
              {runs.map(({ label }) => (
                <th key={label} className="px-3 py-2.5 font-semibold">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {ADVANCED_METRICS.map((metric) => (
              <tr key={metric.label}>
                <th
                  scope="row"
                  className="px-3 py-2 font-medium text-content-secondary"
                >
                  {metric.label}
                </th>
                {runs.map(({ label, run }) => (
                  <td key={label} className="px-3 py-2 text-content">
                    {metric.value(run.metrics)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 text-xs sm:hidden">
        {ADVANCED_METRICS.map((metric) => (
          <div key={metric.label}>
            <dt className="font-semibold text-content-muted">{metric.label}</dt>
            <dd className="mt-1 text-content">
              {runs
                .map(
                  ({ label, run }) => `${label}: ${metric.value(run.metrics)}`,
                )
                .join(" · ")}
            </dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function SubperiodSummary({ runs }: { runs: DiscoveryRunSummary[] }) {
  return (
    <section className="border-t border-border pt-4">
      <h6 className="text-xs font-semibold text-content-secondary">
        Market periods
      </h6>
      <div className="mt-2 overflow-hidden rounded-lg border border-border">
        <table className="w-full text-left text-xs">
          <thead className="bg-surface-subtle text-content-muted">
            <tr>
              <th className="px-3 py-2 font-semibold">Period</th>
              <th className="px-3 py-2 font-semibold">Return</th>
              <th className="px-3 py-2 font-semibold">Sharpe</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {runs.map((run, index) => {
              const match = /subperiod:(\d{4})_(\d{4})/.exec(run.run_id);
              const label = match
                ? `${match[1]}–${match[2]}`
                : `Period ${index + 1}`;
              return (
                <tr key={run.run_id}>
                  <td className="px-3 py-2 text-content-secondary">{label}</td>
                  <td className="px-3 py-2 font-semibold text-content">
                    {run.metrics.total_return_pct.toFixed(2)}%
                  </td>
                  <td className="px-3 py-2 font-semibold text-content">
                    {run.metrics.sharpe_ratio.toFixed(2)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function DiagnosticsSummary({
  diagnostic,
}: {
  diagnostic: SelectionDiagnostics | undefined;
}) {
  if (!diagnostic) return null;
  return (
    <section className="border-t border-border pt-4">
      <h6 className="text-xs font-semibold text-content-secondary">
        Robustness diagnostics
      </h6>
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 text-xs sm:grid-cols-3">
        <div>
          <dt className="font-semibold text-content-muted">Positive periods</dt>
          <dd className="mt-1 font-semibold text-content">
            {diagnostic.positive_subperiod_count}/4
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-content-muted">
            Worst-period Sharpe
          </dt>
          <dd className="mt-1 font-semibold text-content">
            {diagnostic.worst_subperiod_sharpe_ratio.toFixed(2)}
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-content-muted">
            Profit concentration
          </dt>
          <dd className="mt-1 font-semibold text-content">
            {diagnostic.strongest_subperiod_profit_share_pct.toFixed(2)}%
          </dd>
        </div>
        <div>
          <dt className="font-semibold text-content-muted">Family agreement</dt>
          <dd className="mt-1 font-semibold text-content">
            {(diagnostic.family_configuration_agreement * 100).toFixed(0)}%
          </dd>
        </div>
      </dl>
    </section>
  );
}

type EligibilityStatus = "eligible" | "ineligible" | "failed" | "unavailable";

function eligibilityStatus(
  candidate: DiscoveryCandidateResult | undefined,
  diagnostic: SelectionDiagnostics | undefined,
): EligibilityStatus {
  if (!candidate) return "unavailable";
  if (candidate.status === "FAILED" || candidate.failure) return "failed";
  if (!diagnostic) return "unavailable";
  return diagnostic.eligible ? "eligible" : "ineligible";
}

function eligibilityLabel(status: EligibilityStatus): string {
  return {
    eligible: "Eligible",
    ineligible: "Not eligible",
    failed: "Run failed",
    unavailable: "Unavailable",
  }[status];
}

function EligibilitySummary({
  candidate,
  diagnostic,
}: {
  candidate: DiscoveryCandidateResult | undefined;
  diagnostic: SelectionDiagnostics | undefined;
}) {
  const status = eligibilityStatus(candidate, diagnostic);
  if (status === "eligible") return null;
  const failures = candidate?.eligibility_failures ?? [];

  return (
    <section className="border-t border-border pt-4">
      <h5 className="text-xs font-semibold text-content-secondary">Eligibility notes</h5>
      <p className="mt-2 text-sm leading-6 text-content-secondary">
        {status === "ineligible"
            ? "Not eligible for selector review."
            : status === "failed"
              ? "The historical run failed, so this configuration cannot be reviewed by the selector."
              : "Eligibility is unavailable because a complete candidate result or diagnostic record was not retained."}
      </p>
      {status === "ineligible" && failures.length === 0 ? (
        <p className="mt-2 text-xs leading-5 text-content-muted">
          The recorded diagnostics did not meet the selection criteria.
        </p>
      ) : null}
      {failures.length > 0 ? (
        <div className="mt-3">
          <p className="text-xs font-semibold text-content-secondary">Eligibility checks</p>
          <div className="mt-2">
            <TextList items={failures} tone="warning" />
          </div>
        </div>
      ) : null}
      {candidate?.failure ? (
        <p className="mt-3 text-sm leading-6 text-danger">{candidate.failure.message}</p>
      ) : null}
    </section>
  );
}

/*
function VariantComparison({
  variants,
  selectedCandidateIds,
  diagnostics,
}: {
  variants: Partial<Record<ParameterVariant, DiscoveryCandidateResult>>;
  selectedCandidateIds: Set<string>;
  diagnostics: Map<string, SelectionDiagnostics>;
}) {
  const metricValue = (
    candidate: DiscoveryCandidateResult | undefined,
    metric: (typeof COMPARISON_METRICS)[number],
  ) => (candidate?.baseline ? metric.value(candidate.baseline.metrics) : "—");

  return (
    <>
      <div className="mt-4 hidden overflow-hidden rounded-lg border border-border sm:block">
        <table className="w-full table-fixed text-left text-xs">
          <thead className="bg-surface-subtle text-content-muted">
            <tr>
              <th className="w-[30%] px-3 py-2.5 font-semibold">Measure</th>
              {PARAMETER_VARIANTS.map((variant) => {
                const candidate = variants[variant];
                const selected = Boolean(
                  candidate && selectedCandidateIds.has(candidate.candidate_id),
                );
                const status = eligibilityStatus(
                  candidate,
                  candidate ? diagnostics.get(candidate.candidate_id) : undefined,
                );
                return (
                  <th
                    key={variant}
                    className={`px-3 py-2.5 font-semibold ${selected ? "bg-primary-soft text-primary" : ""}`}
                  >
                    <span className="block">{displayVariant(variant)}</span>
                    <span className="mt-2 block"><StatusPill tone={eligibilityTone(status)}>{eligibilityLabel(status)}</StatusPill></span>
                    {selected ? <span className="mt-1 block text-[10px] font-semibold uppercase tracking-wide">Finalist</span> : null}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {COMPARISON_METRICS.map((metric) => (
              <tr key={metric.label}>
                <th
                  scope="row"
                  className="px-3 py-2.5 font-medium text-content-secondary"
                >
                  {metric.label}
                </th>
                {PARAMETER_VARIANTS.map((variant) => {
                  const candidate = variants[variant];
                  const selected = Boolean(
                    candidate &&
                    selectedCandidateIds.has(candidate.candidate_id),
                  );
                  return (
                    <td
                      key={variant}
                      className={`px-3 py-2.5 font-semibold text-content ${selected ? "bg-primary-soft/40" : ""}`}
                    >
                      {metricValue(candidate, metric)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-4 space-y-3 sm:hidden">
        {PARAMETER_VARIANTS.map((variant) => {
          const candidate = variants[variant];
          const selected = Boolean(
            candidate && selectedCandidateIds.has(candidate.candidate_id),
          );
          const status = eligibilityStatus(
            candidate,
            candidate ? diagnostics.get(candidate.candidate_id) : undefined,
          );
          return (
            <section
              key={variant}
              className={`rounded-lg border p-3 ${selected ? "border-primary-border bg-primary-soft/40" : "border-border"}`}
            >
              <div className="flex items-center justify-between gap-3">
                <h5 className="text-sm font-semibold text-content">
                  {displayVariant(variant)}
                </h5>
                <div className="flex flex-wrap justify-end gap-1.5">
                  <StatusPill tone={eligibilityTone(status)}>{eligibilityLabel(status)}</StatusPill>
                  {selected ? <StatusPill tone="primary">Finalist</StatusPill> : null}
                </div>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2">
                {COMPARISON_METRICS.map((metric) => (
                  <div key={metric.label}>
                    <dt className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
                      {metric.label}
                    </dt>
                    <dd className="mt-1 text-sm font-semibold text-content">
                      {metricValue(candidate, metric)}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          );
        })}
      </div>
    </>
  );
}
*/

function HistoricalFamily({
  family,
  candidate,
  diagnostic,
  variant,
  fallbackTitle = "Historical result",
}: {
  family?: StrategyFamilySpec;
  candidate: DiscoveryCandidateResult;
  diagnostic: SelectionDiagnostics | undefined;
  variant: ParameterVariant;
  fallbackTitle?: string;
}) {
  const title = familyTitle(family, fallbackTitle);
  return (
    <article className="border-t border-border pt-5">
      <header>
        <h4 className="text-sm font-semibold text-content">{title} · {displayVariant(variant)}</h4>
        {family ? <p className="mt-1 text-xs text-content-muted">{family.universe.join(", ")} · {family.benchmark}</p> : null}
      </header>
      <div className="mt-4 space-y-4">
        <section>
          <h5 className="text-xs font-semibold text-content-secondary">Stress tests</h5>
          <ScenarioComparison candidate={candidate} />
        </section>
        <ResultDisclosureCard title="More details" icon="diagnostics" contentClassName="space-y-4">
          <EligibilitySummary candidate={candidate} diagnostic={diagnostic} />
          <DiagnosticsSummary diagnostic={diagnostic} />
          {candidate.subperiods.length > 0 ? <SubperiodSummary runs={candidate.subperiods} /> : null}
          {candidate.warnings.length > 0 ? <TextList items={candidate.warnings} tone="warning" /> : null}
          <AdvancedMetrics candidate={candidate} />
        </ResultDisclosureCard>
      </div>
    </article>
  );
  /*
  const title = familyTitle(family, fallbackTitle);
  const availableVariants = PARAMETER_VARIANTS.filter(
    (variant) => variants[variant],
  );
  const activeCandidate = variants[activeVariant];
  const activeDiagnostic = activeCandidate
    ? diagnostics.get(activeCandidate.candidate_id)
    : undefined;
  const eligibleCount = availableVariants.filter((variant) => {
    const candidate = variants[variant];
    return candidate
      ? eligibilityStatus(candidate, diagnostics.get(candidate.candidate_id)) === "eligible"
      : false;
  }).length;
  const candidateCount = family ? PARAMETER_VARIANTS.length : availableVariants.length;

  return (
    <article id={id} className="scroll-mt-36 rounded-lg border border-border p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="text-sm font-semibold leading-6 text-content">
            {title}
          </h4>
          {family ? (
            <p className="mt-1 text-xs text-content-muted">
              {family.universe.join(", ")} · {family.benchmark}
            </p>
          ) : null}
        </div>
        <span className="text-xs font-semibold tabular-nums text-content-secondary">
          {eligibleCount}/{candidateCount} eligible
        </span>
      </div>
      <VariantComparison
        variants={variants}
        selectedCandidateIds={selectedCandidateIds}
        diagnostics={diagnostics}
      />
      <ResultDisclosureCard
        title={`${displayVariant(activeVariant)} configuration details`}
        icon="diagnostics"
        className="mt-4"
      >
        <div className="space-y-4">
          {availableVariants.length > 1 ? (
            <div
              className="flex flex-wrap gap-1 rounded-lg bg-surface-subtle p-1"
              aria-label="Configuration"
            >
              {availableVariants.map((variant) => {
                const candidate = variants[variant];
                const selected = candidate
                  ? selectedCandidateIds.has(candidate.candidate_id)
                  : false;
                return (
                  <button
                    key={variant}
                    type="button"
                    aria-pressed={activeVariant === variant}
                    onClick={() => onActiveVariantChange(variant)}
                    className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${activeVariant === variant ? "bg-surface text-content shadow-card" : "text-content-muted hover:text-content"}`}
                  >
                    {displayVariant(variant)}
                    {selected ? " · finalist" : ""}
                  </button>
                );
              })}
            </div>
          ) : null}
          {activeCandidate ? (
            <>
              <EligibilitySummary
                candidate={activeCandidate}
                diagnostic={activeDiagnostic}
                isFinalist={selectedCandidateIds.has(activeCandidate.candidate_id)}
              />
              <ScenarioComparison candidate={activeCandidate} />
              <DiagnosticsSummary
                diagnostic={activeDiagnostic}
              />
              {activeCandidate.subperiods.length > 0 ? (
                <SubperiodSummary runs={activeCandidate.subperiods} />
              ) : null}
              {activeCandidate.warnings.length > 0 ? (
                <TextList items={activeCandidate.warnings} tone="warning" />
              ) : null}
              <AdvancedMetrics candidate={activeCandidate} />
            </>
          ) : (
            <EmptyResult>
              No historical result is available for this configuration.
            </EmptyResult>
          )}
        </div>
      </ResultDisclosureCard>
    </article>
  );
  */
}

function variantForCandidateId(candidateId: string): ParameterVariant {
  return (
    PARAMETER_VARIANTS.find((variant) => candidateId.endsWith(`-${variant}`)) ??
    "base"
  );
}

type HistoricalFamilyGroup = {
  id: string;
  family?: StrategyFamilySpec;
  variants: Partial<Record<ParameterVariant, DiscoveryCandidateResult>>;
  fallbackTitle?: string;
};

function HistoricalBacktestNavigator({
  groups,
  diagnostics,
  selectedCandidateIds,
  activeGroupId,
  activeCandidateId,
  onSelectGroup,
  onSelectCandidate,
}: {
  groups: HistoricalFamilyGroup[];
  diagnostics: Map<string, SelectionDiagnostics>;
  selectedCandidateIds: Set<string>;
  activeGroupId: string | null;
  activeCandidateId: string | null;
  onSelectGroup: (groupId: string) => void;
  onSelectCandidate: (candidateId: string) => void;
}) {
  const activeGroup = groups.find((group) => group.id === activeGroupId) ?? groups[0];
  const activeVariants = activeGroup
    ? activeGroup.family
      ? PARAMETER_VARIANTS
      : PARAMETER_VARIANTS.filter((variant) => activeGroup.variants[variant])
    : [];
  const configurations = groups.flatMap((group) =>
    (group.family ? PARAMETER_VARIANTS : PARAMETER_VARIANTS.filter((variant) => group.variants[variant])).map((variant) => {
      const candidate = group.variants[variant];
      return { candidate, diagnostic: candidate ? diagnostics.get(candidate.candidate_id) : undefined };
    }),
  );
  const eligibleCount = configurations.filter(({ candidate, diagnostic }) => eligibilityStatus(candidate, diagnostic) === "eligible").length;

  return (
    <section aria-label="Historical backtest configurations" className="space-y-3">
      <div className="flex flex-wrap gap-1.5" aria-label="Strategy family">
        {groups.map((group) => {
          const hasEligible = PARAMETER_VARIANTS.some((variant) => {
            const candidate = group.variants[variant];
            return eligibilityStatus(candidate, candidate ? diagnostics.get(candidate.candidate_id) : undefined) === "eligible";
          });
          const title = familyTitle(group.family, group.fallbackTitle ?? "Historical result");
          return (
            <button
              key={group.id}
              type="button"
              aria-pressed={group.id === activeGroup?.id}
              onClick={() => onSelectGroup(group.id)}
              className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${group.id === activeGroup?.id ? "border-primary-border bg-primary-soft text-primary" : "border-border bg-surface text-content-secondary hover:border-primary-border"}`}
            >
              <span className={`size-1.5 rounded-full ${hasEligible ? "bg-success" : "bg-danger"}`} aria-hidden="true" />
              <span className="max-w-36 truncate">{title}</span>
              <span className="sr-only">{hasEligible ? "Has an eligible configuration" : "No eligible configuration"}</span>
            </button>
          );
        })}
      </div>
      <div className="rounded-xl border border-border bg-surface-subtle/45 p-3">
        <div className="flex items-center gap-2 px-1 text-xs text-content-muted">
          <span className={`size-1.5 rounded-full ${eligibleCount > 0 ? "bg-success" : "bg-danger"}`} aria-hidden="true" />
          <span>{eligibleCount > 0 ? `${eligibleCount} eligible configuration${eligibleCount === 1 ? "" : "s"} · ${selectedCandidateIds.size} finalist${selectedCandidateIds.size === 1 ? "" : "s"}` : "No configuration passed selection — review the results below."}</span>
        </div>
        {activeGroup ? (
          <div className="mt-3 overflow-hidden rounded-lg border border-border bg-surface">
            <div className="grid grid-cols-[minmax(0,1fr)_repeat(3,auto)_auto] gap-x-3 border-b border-border px-3 py-2 text-[10px] font-semibold uppercase tracking-wide text-content-muted">
              <span>Configuration</span><span>Return</span><span>Sharpe</span><span>Drawdown</span><span className="sr-only">Status</span>
            </div>
            <div className="divide-y divide-border">
              {activeVariants.map((variant) => {
                const candidate = activeGroup.variants[variant];
                const status = eligibilityStatus(candidate, candidate ? diagnostics.get(candidate.candidate_id) : undefined);
                return (
                  <div key={variant} className={`grid grid-cols-[minmax(0,1fr)_repeat(3,auto)_auto] items-center gap-x-3 px-3 py-2.5 text-xs ${candidate?.candidate_id === activeCandidateId ? "bg-primary-soft/45" : ""}`}>
                    <span className="font-semibold text-content">{displayVariant(variant)}</span>
                    <span className="tabular-nums text-content-secondary">{candidate?.baseline ? `${candidate.baseline.metrics.total_return_pct.toFixed(2)}%` : "—"}</span>
                    <span className="tabular-nums text-content-secondary">{candidate?.baseline ? candidate.baseline.metrics.sharpe_ratio.toFixed(2) : "—"}</span>
                    <span className="tabular-nums text-content-secondary">{candidate?.baseline ? `${candidate.baseline.metrics.max_drawdown_pct.toFixed(2)}%` : "—"}</span>
                    <span className={`size-2 rounded-full ${status === "eligible" ? "bg-success" : status === "unavailable" ? "bg-content-subtle" : "bg-danger"}`} title={eligibilityLabel(status)}><span className="sr-only">{eligibilityLabel(status)}</span></span>
                  </div>
                );
              })}
            </div>
          </div>
        ) : null}
      </div>
      {activeGroup ? (
        <div className="flex flex-wrap gap-1.5" aria-label="View configuration details">
          {activeVariants.map((variant) => {
            const candidate = activeGroup.variants[variant];
            return (
              <button
                key={variant}
                type="button"
                disabled={!candidate}
                aria-pressed={candidate?.candidate_id === activeCandidateId}
                onClick={() => candidate && onSelectCandidate(candidate.candidate_id)}
                className={`rounded-md border px-2.5 py-1.5 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${candidate?.candidate_id === activeCandidateId ? "border-primary-border bg-primary-soft text-primary" : "border-border bg-surface text-content-secondary hover:border-primary-border"} ${!candidate ? "cursor-not-allowed opacity-50" : ""}`}
              >
                View {displayVariant(variant)}
              </button>
            );
          })}
        </div>
      ) : null}
    </section>
  );
  /*
  const configurations = groups.flatMap((group) => {
    const variants = group.family
      ? PARAMETER_VARIANTS
      : PARAMETER_VARIANTS.filter((variant) => group.variants[variant]);
    return variants.map((variant) => {
      const candidate = group.variants[variant];
      return { group, variant, candidate, diagnostic: candidate ? diagnostics.get(candidate.candidate_id) : undefined };
    });
  });
  const eligibleCount = configurations.filter(({ candidate, diagnostic }) => (
    eligibilityStatus(candidate, diagnostic) === "eligible"
  )).length;

  return (
    <section aria-label="Historical backtest configurations" className="rounded-xl border border-border bg-surface-subtle/45 p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 px-1">
        <p className="text-xs font-semibold uppercase tracking-wide text-content-secondary">Configurations</p>
        <p className="text-xs tabular-nums text-content-muted">
          {eligibleCount} of {configurations.length} eligible · {selectedCandidateIds.size} {selectedCandidateIds.size === 1 ? "finalist" : "finalists"}
        </p>
      </div>
      <div className="mt-3 space-y-2">
        {groups.map((group) => {
          const title = familyTitle(group.family, group.fallbackTitle ?? "Historical result");
          const variants = group.family ? PARAMETER_VARIANTS : PARAMETER_VARIANTS.filter((variant) => group.variants[variant]);
          return (
            <section key={group.id} className="overflow-hidden rounded-lg border border-border bg-surface">
              <h4 className="truncate border-b border-border px-3 py-2 text-xs font-semibold text-content-secondary" title={title}>{title}</h4>
              <div className="divide-y divide-border">
                {variants.map((variant) => {
                  const candidate = group.variants[variant];
                  const status = eligibilityStatus(candidate, candidate ? diagnostics.get(candidate.candidate_id) : undefined);
                  const isFinalist = Boolean(candidate && selectedCandidateIds.has(candidate.candidate_id));
                  return (
                    <button
                      key={variant}
                      type="button"
                      disabled={!candidate}
                      aria-pressed={candidate ? candidate.candidate_id === activeCandidateId : undefined}
                      aria-label={`${title}, ${displayVariant(variant)} configuration: ${eligibilityLabel(status)}${isFinalist ? ", finalist" : ""}`}
                      onClick={() => candidate && onSelectCandidate(candidate.candidate_id)}
                      className={`grid w-full grid-cols-[minmax(0,1fr)_auto] gap-x-3 px-3 py-2.5 text-left transition focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-focus ${candidate?.candidate_id === activeCandidateId ? "bg-primary-soft/55" : "hover:bg-surface-subtle/70"} ${!candidate ? "cursor-not-allowed opacity-65" : ""}`}
                    >
                      <span>
                        <span className="block text-xs font-semibold text-content">{displayVariant(variant)}</span>
                        <span className="mt-1 grid grid-cols-3 gap-x-3 text-[10px] text-content-muted">
                          <span>Return <strong className="font-semibold text-content-secondary">{candidate?.baseline ? `${candidate.baseline.metrics.total_return_pct.toFixed(2)}%` : "—"}</strong></span>
                          <span>Sharpe <strong className="font-semibold text-content-secondary">{candidate?.baseline ? candidate.baseline.metrics.sharpe_ratio.toFixed(2) : "—"}</strong></span>
                          <span>Drawdown <strong className="font-semibold text-content-secondary">{candidate?.baseline ? `${candidate.baseline.metrics.max_drawdown_pct.toFixed(2)}%` : "—"}</strong></span>
                        </span>
                      </span>
                      <StatusPill tone={eligibilityTone(status)}>{eligibilityLabel(status)}{isFinalist ? " · finalist" : ""}</StatusPill>
                    </button>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>
    </section>
  );
  /*
  const configurations = groups.flatMap((group) =>
    (group.family ? PARAMETER_VARIANTS : PARAMETER_VARIANTS.filter((variant) => group.variants[variant])).map((variant) => {
      const candidate = group.variants[variant];
      return {
        candidate,
        diagnostic: candidate ? diagnostics.get(candidate.candidate_id) : undefined,
      };
    }),
  );
  const eligibleCount = configurations.filter(
    ({ candidate, diagnostic }) => eligibilityStatus(candidate, diagnostic) === "eligible",
  ).length;

  return (
    <nav
      aria-label="Historical backtest configurations"
      className="sticky top-0 z-20 -mx-1 rounded-xl border border-border bg-surface/95 p-3 shadow-card backdrop-blur"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <p className="text-sm font-semibold text-content">Backtest eligibility</p>
        <p className="text-xs tabular-nums text-content-muted">
          {eligibleCount} of {configurations.length} configurations eligible · {selectedCandidateIds.size} {selectedCandidateIds.size === 1 ? "finalist" : "finalists"}
        </p>
      </div>
      <div className="mt-3 space-y-2">
        {groups.map((group) => {
          const title = familyTitle(group.family, group.fallbackTitle ?? "Historical result");
          const activeVariant = activeVariants[group.id] ?? defaultVariantFor(group.variants, selectedCandidateIds);
          const variants = group.family
            ? PARAMETER_VARIANTS
            : PARAMETER_VARIANTS.filter((variant) => group.variants[variant]);
          return (
            <section key={group.id} className="min-w-0 rounded-lg bg-surface-subtle/60 p-2">
              <p className="truncate px-1 text-xs font-semibold text-content-secondary" title={title}>
                {title}
              </p>
              <div className="mt-2 flex gap-1 overflow-x-auto pb-0.5">
                {variants.map((variant) => {
                  const candidate = group.variants[variant];
                  const status = eligibilityStatus(
                    candidate,
                    candidate ? diagnostics.get(candidate.candidate_id) : undefined,
                  );
                  const isFinalist = Boolean(candidate && selectedCandidateIds.has(candidate.candidate_id));
                  const isActive = activeVariant === variant;
                  return (
                    <button
                      key={variant}
                      type="button"
                      aria-pressed={isActive}
                      aria-label={`${title}, ${displayVariant(variant)} configuration: ${eligibilityLabel(status)}${isFinalist ? ", finalist" : ""}`}
                      onClick={() => onSelect(group, variant)}
                      className={`min-w-28 rounded-md border px-2 py-1.5 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${eligibilitySurfaceClass(status)} ${isActive ? "ring-1 ring-primary-border" : "hover:border-primary-border"}`}
                    >
                      <span className="block text-[10px] font-semibold uppercase tracking-wide text-content-muted">
                        {displayVariant(variant)}
                      </span>
                      <span className="mt-0.5 block text-xs font-semibold text-content">
                        {eligibilityLabel(status)}
                      </span>
                      {isFinalist ? <span className="mt-0.5 block text-[10px] font-semibold text-primary">Finalist</span> : null}
                    </button>
                  );
                })}
              </div>
            </section>
          );
        })}
      </div>
    </nav>
  );
  */
}

function DiscoveryDetails({
  discovery,
  families = [],
  selection = null,
}: {
  discovery: DiscoveryResult | null;
  families?: StrategyFamilySpec[];
  selection?: StrategySelection | null;
}) {
  const [selectedGroupId, setSelectedGroupId] = useState<string | null>(null);
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);
  const selectedCandidateIds = new Set(
    selection?.selections.map((item) => item.candidate_id) ?? [],
  );
  const diagnostics = new Map(
    discovery?.diagnostics.map((item) => [item.candidate_id, item]) ?? [],
  );
  const matchedCandidateIds = new Set<string>();
  const familyGroups = families
    .map((family) => {
      const variants: Partial<
        Record<ParameterVariant, DiscoveryCandidateResult>
      > = {};
      for (const variant of PARAMETER_VARIANTS) {
        const candidate = discovery?.candidates.find(
          (item) => item.candidate_id === `${family.family_id}-${variant}`,
        );
        if (candidate) {
          variants[variant] = candidate;
          matchedCandidateIds.add(candidate.candidate_id);
        }
      }
      return { id: family.family_id, family, variants };
    })
  const unmatched =
    discovery?.candidates.filter(
      (candidate) => !matchedCandidateIds.has(candidate.candidate_id),
    ) ?? [];
  const groups: HistoricalFamilyGroup[] = [
    ...familyGroups,
    ...unmatched.map((candidate) => ({
      id: candidate.candidate_id,
      variants: { [variantForCandidateId(candidate.candidate_id)]: candidate },
    })),
  ];

  const availableConfigurations = groups.flatMap((group) => {
    const variants = group.family
      ? PARAMETER_VARIANTS
      : PARAMETER_VARIANTS.filter((variant) => group.variants[variant]);
    return variants.flatMap((variant) => {
      const candidate = group.variants[variant];
      return candidate ? [{ group, variant, candidate }] : [];
    });
  });
  const activeGroup = groups.find((group) => group.id === selectedGroupId)
    ?? groups.find((group) => PARAMETER_VARIANTS.some((variant) => {
      const candidate = group.variants[variant];
      return Boolean(candidate && selectedCandidateIds.has(candidate.candidate_id));
    }))
    ?? groups[0];
  const activeConfiguration = availableConfigurations.find(({ group, candidate }) => (
    group.id === activeGroup?.id && candidate.candidate_id === selectedCandidateId
  )) ?? availableConfigurations.find(({ group, candidate }) => (
    group.id === activeGroup?.id && selectedCandidateIds.has(candidate.candidate_id)
  )) ?? availableConfigurations.find(({ group, variant }) => (
    group.id === activeGroup?.id && variant === "base"
  )) ?? availableConfigurations.find(({ group }) => group.id === activeGroup?.id)
    ?? availableConfigurations[0];

  return (
    <div className="space-y-5">
      {!discovery ? <EmptyResult>The campaign stopped before discovery.</EmptyResult> : null}
      {discovery?.failure ? (
        <p className="rounded-lg border border-danger-border bg-danger-soft p-3 text-sm text-danger">{discovery.failure.message}</p>
      ) : null}
      {discovery && groups.length > 0 ? (
        <HistoricalBacktestNavigator
          groups={groups}
          diagnostics={diagnostics}
          selectedCandidateIds={selectedCandidateIds}
          activeGroupId={activeGroup?.id ?? null}
          activeCandidateId={activeConfiguration?.candidate.candidate_id ?? null}
          onSelectGroup={setSelectedGroupId}
          onSelectCandidate={setSelectedCandidateId}
        />
      ) : null}
      {discovery && groups.length === 0 ? <EmptyResult>No historical configurations were produced.</EmptyResult> : null}
      {activeConfiguration ? (
        <HistoricalFamily
          family={activeConfiguration.group.family}
          candidate={activeConfiguration.candidate}
          diagnostic={diagnostics.get(activeConfiguration.candidate.candidate_id)}
          variant={activeConfiguration.variant}
          fallbackTitle={activeConfiguration.group.fallbackTitle}
        />
      ) : null}
    </div>
  );
}

function SelectionDetails({
  selection,
  discovery,
  families = [],
}: {
  selection: StrategySelection | null;
  discovery: DiscoveryResult | null;
  families?: StrategyFamilySpec[];
}) {
  const diagnosticEvidence = (reference: string): ClaimEvidenceItem => {
    const match = /^diagnostics\.([^.]+)\.([^.]+)$/.exec(reference);
    const diagnostic = match
      ? discovery?.diagnostics.find((item) => item.candidate_id === match[1])
      : undefined;
    const field = match?.[2];
    const value =
      diagnostic && field && field in diagnostic
        ? diagnostic[field as keyof typeof diagnostic]
        : undefined;
    return {
      reference,
      data: value === undefined ? undefined : { [field ?? "value"]: value },
      relationship: "cited",
      sourceHint: "Selection analysis",
      contextLabel: "Finalist selection",
    };
  };

  return (
    <ResultSection title="Validation finalists">
      <div className="space-y-3">
        {!selection || selection.selections.length === 0 ? (
          <EmptyResult>No eligible finalist was selected.</EmptyResult>
        ) : (
          selection.selections.map((item) => (
            <article
              key={item.candidate_id}
              className="rounded-lg border border-border p-4"
            >
              <h4 className="text-sm font-semibold text-content">
                {familyTitle(
                  families.find(
                    (family) => family.family_id === item.family_id,
                  ),
                  "Selected strategy",
                )}
              </h4>
              <p className="mt-1 text-xs text-content-muted">
                {displayVariant(
                  item.candidate_id.slice(`${item.family_id}-`.length),
                )}{" "}
                configuration
              </p>
              {item.reasons.map((reason, index) => (
                <article
                  key={`${item.candidate_id}-${index}`}
                  className="mt-3 border-t border-border pt-3 first:border-t-0 first:pt-0"
                >
                  <p className="text-sm leading-6 text-content-secondary">
                    {reason.text}
                  </p>
                  <ClaimEvidenceDisclosure
                    evidence={reason.evidence_refs.map(diagnosticEvidence)}
                  />
                </article>
              ))}
            </article>
          ))
        )}
      </div>
    </ResultSection>
  );
}

function CampaignStageDetails({
  campaign,
  agent,
  evidence,
  evidenceStatus,
  evidenceError,
}: {
  campaign: ResearchCampaignResult;
  agent: WorkflowAgent;
  evidence: WorkflowEvidenceRecord[];
  evidenceStatus: WorkflowEvidenceStatus;
  evidenceError: string | null;
}) {
  if (agent.team === "analyst") {
    return agent.analystReport ? (
      <AnalystReportCard
        reports={[agent.analystReport]}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    ) : (
      <StageSummary agent={agent} />
    );
  }
  if (agent.team === "handoff") return <StageSummary agent={agent} />;
  if (agent.stage === "thesis_researcher") {
    return (
      <ThesisDetails
        theses={campaign.theses}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    );
  }
  if (agent.stage === "strategy_researcher") {
    return (
      <StrategyDetails
        families={campaign.strategy_families}
        theses={campaign.theses}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    );
  }
  if (agent.stage === "strategy_preflight") {
    return agent.artifact?.kind === "strategy_preflight_report" ? (
      <PreflightDetails
        report={agent.artifact.payload as StrategyPreflightReport}
      />
    ) : (
      <StrategyDetails
        families={campaign.strategy_families}
        theses={campaign.theses}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    );
  }
  if (agent.stage === "discovery_backtests") {
    return (
      <DiscoveryDetails
        discovery={campaign.discovery}
        families={campaign.strategy_families}
        selection={campaign.selection}
      />
    );
  }
  if (agent.stage === "strategy_selector") {
    return (
      <SelectionDetails
        selection={campaign.selection}
        discovery={campaign.discovery}
        families={campaign.strategy_families}
      />
    );
  }
  if (agent.team === "validation") {
    const validation = agent.executionId
      ? campaign.validations.find(
          (item) => item.hypothesis_id === agent.executionId,
        )?.result
      : campaign.validations.length === 1
        ? campaign.validations[0]?.result
        : undefined;
    return validation ? (
      <ValidationStageDetails result={validation} agent={agent} />
    ) : (
      <StageSummary agent={agent} />
    );
  }
  return <ResearchCampaignReport campaign={campaign} />;
}

function PreflightDetails({ report }: { report: StrategyPreflightReport }) {
  return (
    <ResultSection title="Strategy review">
      <div className="space-y-4">
        {report.repair_attempted ? (
          <p className="text-xs text-warning">
            One deterministic repair was requested before discovery.
          </p>
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          {report.families.map((family, index) => (
            <article
              key={family.family_id}
              className="rounded-xl border border-border bg-surface p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
                    Strategy candidate {index + 1}
                  </p>
                  <h4 className="mt-1 text-sm font-semibold leading-6 text-content">
                    {familyTitle(
                      family.frozen_family ?? undefined,
                      "Strategy review",
                    )}
                  </h4>
                </div>
                <span
                  className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${family.status === "ACCEPTED" ? "border-success-border bg-success-soft text-success" : "border-warning-border bg-warning-soft text-warning"}`}
                >
                  {family.status === "ACCEPTED"
                    ? "Cleared for testing"
                    : "Needs revision"}
                </span>
              </div>
              {family.frozen_family?.rationale ? (
                <div className="mt-4 border-t border-border pt-3">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-content-muted">
                    Why this candidate
                  </p>
                  <p className="mt-1 text-sm leading-6 text-content-secondary">
                    {family.frozen_family.rationale}
                  </p>
                </div>
              ) : null}
              {family.family_errors.length > 0 ? (
                <div className="mt-3">
                  <TextList items={family.family_errors} tone="warning" />
                </div>
              ) : null}
              {family.configurations.some((item) => item.errors.length > 0) ? (
                <div className="mt-3 grid gap-2 sm:grid-cols-3">
                  {family.configurations
                    .filter((item) => item.errors.length > 0)
                    .map((item) => (
                      <section
                        key={item.parameter_set_id}
                        className="rounded-lg border border-warning-border bg-warning-soft p-3"
                      >
                        <p className="text-xs font-semibold text-warning">
                          {displayVariant(item.parameter_set_id)}
                        </p>
                        <div className="mt-2">
                          <TextList items={item.errors} tone="warning" />
                        </div>
                      </section>
                    ))}
                </div>
              ) : null}
            </article>
          ))}
        </div>
      </div>
    </ResultSection>
  );
}

function ProgressiveExperimentDetails({
  experiment,
}: {
  experiment: ProgressiveValidationExperiment;
}) {
  return <ValidationExperimentCard progress={experiment} />;
}

function ProgressiveInvestigatorDetails({
  report,
}: {
  report: InvestigatorReport;
}) {
  return <ValidationInvestigatorCard report={report} />;
}

function ProgressiveVerdictDetails({
  verdict,
}: {
  verdict: ValidationVerdict;
}) {
  return <ValidationVerdictCard verdict={verdict} />;
}

function ProgressiveFinalistDetails({
  finalist,
}: {
  finalist: ProgressiveFinalistValidation;
}) {
  return (
    <div className="space-y-4">
      <ProgressiveVerdictDetails verdict={finalist.verdict} />
      <p className="rounded-lg border border-border bg-surface-subtle/50 p-3 text-xs text-content-muted">
        {finalist.investigator_reports.length} investigator reports and{" "}
        {finalist.view_refs.length} compiled evidence views are ready. Full
        charts load with the final campaign result.
      </p>
    </div>
  );
}

export function WorkflowStageArtifactDetails({
  artifact,
  agent,
  agents,
  evidence = [],
  evidenceStatus = "ready",
  evidenceError = null,
}: {
  artifact: WorkflowStageArtifact;
  agent: WorkflowAgent;
  agents: WorkflowAgent[];
  evidence?: WorkflowEvidenceRecord[];
  evidenceStatus?: WorkflowEvidenceStatus;
  evidenceError?: string | null;
}) {
  const thesisArtifact = agents.find(
    (item) => item.stage === "thesis_researcher",
  )?.artifact;
  const strategyArtifact = agents.find(
    (item) => item.stage === "strategy_researcher",
  )?.artifact;
  const discoveryArtifact = agents.find(
    (item) => item.stage === "discovery_backtests",
  )?.artifact;
  if (artifact.kind === "thesis_research_result") {
    return (
      <ThesisDetails
        theses={(artifact.payload as ThesisResearchResult).theses}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    );
  }
  if (artifact.kind === "strategy_research_result") {
    const theses =
      thesisArtifact?.kind === "thesis_research_result"
        ? (thesisArtifact.payload as ThesisResearchResult).theses
        : [];
    return (
      <StrategyDetails
        families={(artifact.payload as StrategyResearchResult).families}
        theses={theses}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    );
  }
  if (artifact.kind === "strategy_preflight_report")
    return (
      <PreflightDetails report={artifact.payload as StrategyPreflightReport} />
    );
  if (artifact.kind === "discovery_result") {
    const families =
      strategyArtifact?.kind === "strategy_research_result"
        ? (strategyArtifact.payload as StrategyResearchResult).families
        : [];
    return (
      <DiscoveryDetails
        discovery={artifact.payload as DiscoveryResult}
        families={families}
      />
    );
  }
  if (artifact.kind === "strategy_selection") {
    const discovery =
      discoveryArtifact?.kind === "discovery_result"
        ? (discoveryArtifact.payload as DiscoveryResult)
        : null;
    const families =
      strategyArtifact?.kind === "strategy_research_result"
        ? (strategyArtifact.payload as StrategyResearchResult).families
        : [];
    return (
      <SelectionDetails
        selection={artifact.payload as StrategySelection}
        discovery={discovery}
        families={families}
      />
    );
  }
  if (artifact.kind === "validation_experiment")
    return (
      <ProgressiveExperimentDetails
        experiment={artifact.payload as ProgressiveValidationExperiment}
      />
    );
  if (artifact.kind === "investigator_report")
    return (
      <ProgressiveInvestigatorDetails
        report={artifact.payload as InvestigatorReport}
      />
    );
  if (artifact.kind === "validation_verdict")
    return (
      <ProgressiveVerdictDetails
        verdict={artifact.payload as ValidationVerdict}
      />
    );
  if (artifact.kind === "finalist_validation_summary")
    return (
      <ProgressiveFinalistDetails
        finalist={artifact.payload as ProgressiveFinalistValidation}
      />
    );
  return <StageSummary agent={agent} />;
}

export function WorkflowResultDetails({
  result,
  agent,
  evidence = [],
  evidenceStatus = "ready",
  evidenceError = null,
}: {
  result: JobResultEnvelope;
  agent: WorkflowAgent;
  evidence?: WorkflowEvidenceRecord[];
  evidenceStatus?: WorkflowEvidenceStatus;
  evidenceError?: string | null;
}) {
  if (result.kind === "analyst_text") return null;
  if (result.kind === "analyst_bundle") {
    return (
      <AnalystReport
        bundle={result.payload}
        agent={agent}
        evidence={evidence}
        evidenceStatus={evidenceStatus}
        evidenceError={evidenceError}
      />
    );
  }
  if (result.kind === "validation_run")
    return <ValidationStageDetails result={result.payload} agent={agent} />;
  return (
    <CampaignStageDetails
      campaign={result.payload}
      agent={agent}
      evidence={evidence}
      evidenceStatus={evidenceStatus}
      evidenceError={evidenceError}
    />
  );
}
