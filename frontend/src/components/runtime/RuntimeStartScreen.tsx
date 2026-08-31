import { useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import type { RuntimeJob } from "@/api/runtimeTypes";
import { Button, TextArea } from "@/components/ui";
import { ResearchHeader } from "./ResearchHeader";
import { RunSelector } from "./RunSelector";

const SUGGESTIONS = [
  "Is NVDA's AI-driven growth durable enough to support a momentum strategy over the next market cycle?",
  "What are the largest fundamental and market risks facing AAPL over the next twelve months?",
];

interface RuntimeStartScreenProps {
  jobs: RuntimeJob[];
  isSubmitting: boolean;
  error: string | null;
  onSubmit: (question: string) => Promise<void>;
  onSelectRun: (jobId: string) => void;
  onHome: () => void;
}

export function RuntimeStartScreen({
  jobs,
  isSubmitting,
  error,
  onSubmit,
  onSelectRun,
  onHome,
}: RuntimeStartScreenProps) {
  const [question, setQuestion] = useState("");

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
    <main className="flex min-h-screen flex-col bg-canvas text-content">
      <ResearchHeader onHome={onHome} />
      <div className="absolute right-6 top-4 z-20">
        <RunSelector jobs={jobs} onSelect={onSelectRun} align="right" />
      </div>

      <section className="flex flex-1 items-center justify-center px-6 pb-24 pt-12">
        <div className="w-full max-w-3xl text-center">
          <h1 className="mt-3 text-4xl font-semibold tracking-tight text-content sm:text-5xl">
            Alpha Agents
          </h1>
          <p className="mx-auto mt-4 max-w-xl text-sm leading-relaxed text-content-muted sm:text-base">
            Multi-agent quantitative research platform built to discover and
            validate investment strategies.
          </p>

          <form onSubmit={submit} className="mx-auto mt-8 max-w-2xl text-left">
            <div className="rounded-2xl border border-border-strong bg-surface p-3 shadow-card focus-within:border-primary focus-within:ring-2 focus-within:ring-primary-border">
              <TextArea
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={onKeyDown}
                rows={3}
                placeholder="Ask a research question..."
                className="w-full border-0 bg-transparent px-2 py-1 text-base shadow-none focus:border-transparent focus:ring-0"
              />
              <div className="mt-2 flex items-center justify-between px-1 pb-1">
                <span className="text-xs text-content-muted">
                  Enter to run · Shift+Enter for a new line
                </span>
                <Button
                  type="submit"
                  disabled={isSubmitting || !question.trim()}
                >
                  {isSubmitting ? "Starting..." : "Start research"}
                </Button>
              </div>
            </div>
            {error ? <p className="mt-3 text-sm text-danger">{error}</p> : null}
          </form>

          <div className="mx-auto mt-5 flex max-w-2xl flex-wrap justify-center gap-2.5">
            {SUGGESTIONS.map((suggestion, index) => (
              <button
                key={suggestion}
                type="button"
                onClick={() => setQuestion(suggestion)}
                className="max-w-sm rounded-xl border border-border-strong bg-surface px-4 py-2.5 text-left text-sm text-content-secondary transition hover:border-primary-border hover:bg-primary-soft hover:text-primary"
              >
                <span className="mr-2 text-xs font-semibold text-content-muted">
                  0{index + 1}
                </span>
                {suggestion}
              </button>
            ))}
          </div>
        </div>
      </section>
    </main>
  );
}
