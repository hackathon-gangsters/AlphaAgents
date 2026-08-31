import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type {
  FormEvent,
  KeyboardEvent as ReactKeyboardEvent,
  MouseEvent as ReactMouseEvent,
} from "react";
import { Button } from "@/components/ui";
import { usePromptSubmission } from "@/hooks/usePromptSubmission";

interface SuggestionPrompt {
  label: string;
  text: string;
}

type SuggestionIcon = "data" | "backtest" | "analysis";

interface SuggestionGroup {
  id: string;
  label: string;
  icon: SuggestionIcon;
  prompts: SuggestionPrompt[];
}

const DEFAULT_PLACEHOLDER = "How can I help you today?";
const PREVIEW_DEBOUNCE_MS = 180;
const DROPDOWN_TRANSITION_MS = 180;
const PREVIEW_FADE_MS = 180;

const suggestionGroups: SuggestionGroup[] = [
  {
    id: "data_explorer",
    label: "Data Explorer",
    icon: "data",
    prompts: [
      {
        label: "Recent AAPL analysis",
        text: "Have a look at AAPL dataset and analyze its recent performance",
      },
      {
        label: "Explore US tech sector",
        text: "Show me US tech sector from 2010 to 2015",
      },
      {
        label: "Top performers analysis",
        text: "Identify the top 10 S&P 500 performers over the past 5 years and analyze their risk profile.",
      },
    ],
  },
  {
    id: "strategy_backtest",
    label: "Strategy Backtest",
    icon: "backtest",
    prompts: [
      {
        label: "Moving average crossover",
        text: "Backtest a 50/200-day moving average crossover on AAPL from 2015 to 2024 with 0.1% transaction costs.",
      },
      {
        label: "RSI mean reversion",
        text: "Buy S&P 500 tech sector stocks when RSI(2) drops below 10 and exit when above 60. Test from 2010 to 2024.",
      },
      {
        label: "52-week breakout",
        text: "Backtest a 52-week breakout strategy on S&P 500 biotechnology sector stocks with a 10% stop loss from 2010 to 2024.",
      },
    ],
  },
];

function renderGroupIcon(icon: SuggestionIcon) {
  if (icon === "data") {
    return (
      <svg
        viewBox="0 0 20 20"
        aria-hidden="true"
        className="size-4 stroke-current"
      >
        <path
          d="M3 5h14M3 10h14M3 15h14"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
      </svg>
    );
  }
  if (icon === "backtest") {
    return (
      <svg
        viewBox="0 0 20 20"
        aria-hidden="true"
        className="size-4 stroke-current"
      >
        <path
          d="M4 14l4-4 3 2 5-6"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M4 4v12h12"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    );
  }
  return (
    <svg
      viewBox="0 0 20 20"
      aria-hidden="true"
      className="size-4 stroke-current"
    >
      <circle cx="10" cy="10" r="6" strokeWidth="1.6" fill="none" />
      <path d="M10 6v4l3 2" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

export function InitialHomepage() {
  const { isBusy, submitPrompt } = usePromptSubmission();

  const [prompt, setPrompt] = useState("");
  const [openGroupId, setOpenGroupId] = useState<string | null>(null);
  const [renderedGroupId, setRenderedGroupId] = useState<string | null>(null);
  const [isDropdownVisible, setIsDropdownVisible] = useState(false);
  const [previewText, setPreviewText] = useState<string | null>(null);
  const [displayedPreviewText, setDisplayedPreviewText] = useState<
    string | null
  >(null);
  const [isPreviewVisible, setIsPreviewVisible] = useState(false);
  const [focusedPromptIndex, setFocusedPromptIndex] = useState<number>(-1);
  const [hoveredPromptIndex, setHoveredPromptIndex] = useState<number | null>(
    null,
  );
  const containerRef = useRef<HTMLDivElement | null>(null);
  const tileRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const dropdownItemRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const dropdownPanelRef = useRef<HTMLDivElement | null>(null);
  const previewTimerRef = useRef<number | null>(null);
  const dropdownCloseTimerRef = useRef<number | null>(null);
  const previewFadeTimerRef = useRef<number | null>(null);

  const renderedGroup = useMemo(
    () =>
      suggestionGroups.find((group) => group.id === renderedGroupId) ?? null,
    [renderedGroupId],
  );

  const clearDropdownCloseTimer = () => {
    if (dropdownCloseTimerRef.current !== null) {
      window.clearTimeout(dropdownCloseTimerRef.current);
      dropdownCloseTimerRef.current = null;
    }
  };

  const closeDropdown = useCallback(() => {
    clearDropdownCloseTimer();
    setOpenGroupId(null);
    setIsDropdownVisible(false);
    setFocusedPromptIndex(-1);
    setHoveredPromptIndex(null);
    setPreviewText(null);
    dropdownCloseTimerRef.current = window.setTimeout(() => {
      setRenderedGroupId(null);
    }, DROPDOWN_TRANSITION_MS);
  }, []);

  const clearPreviewTimer = () => {
    if (previewTimerRef.current !== null) {
      window.clearTimeout(previewTimerRef.current);
      previewTimerRef.current = null;
    }
  };

  const clearPreviewFadeTimer = () => {
    if (previewFadeTimerRef.current !== null) {
      window.clearTimeout(previewFadeTimerRef.current);
      previewFadeTimerRef.current = null;
    }
  };

  const schedulePreview = (text: string | null) => {
    clearPreviewTimer();
    previewTimerRef.current = window.setTimeout(() => {
      setPreviewText(text);
    }, PREVIEW_DEBOUNCE_MS);
  };

  const applyPreview = (text: string) => {
    if (prompt.trim()) return;
    schedulePreview(text);
  };

  useEffect(() => {
    if (!renderedGroupId) return undefined;

    const handlePointerDown = (event: Event) => {
      const target = event.target as Node | null;
      if (
        dropdownPanelRef.current &&
        target &&
        !dropdownPanelRef.current.contains(target)
      ) {
        closeDropdown();
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("touchstart", handlePointerDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("touchstart", handlePointerDown);
    };
  }, [renderedGroupId, closeDropdown]);

  useEffect(() => {
    if (!renderedGroupId) return undefined;

    const handleEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const tileToFocus = openGroupId ?? renderedGroupId;
      closeDropdown();
      if (tileToFocus) tileRefs.current[tileToFocus]?.focus();
    };

    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("keydown", handleEscape);
    };
  }, [openGroupId, renderedGroupId, closeDropdown]);

  useEffect(
    () => () => {
      clearPreviewTimer();
      clearDropdownCloseTimer();
      clearPreviewFadeTimer();
    },
    [],
  );

  useEffect(() => {
    clearPreviewFadeTimer();
    if (previewText) {
      window.requestAnimationFrame(() => {
        setDisplayedPreviewText(previewText);
        setIsPreviewVisible(true);
      });
      return;
    }

    window.requestAnimationFrame(() => {
      setIsPreviewVisible(false);
    });
    previewFadeTimerRef.current = window.setTimeout(() => {
      setDisplayedPreviewText(null);
    }, PREVIEW_FADE_MS);
  }, [previewText]);

  useEffect(() => {
    if (!renderedGroup) {
      dropdownItemRefs.current = [];
      return;
    }
    dropdownItemRefs.current = Array.from(
      { length: renderedGroup.prompts.length },
      () => null,
    );
  }, [renderedGroup]);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const trimmedPrompt = prompt.trim();
    if (!trimmedPrompt || isBusy) return;
    await submitPrompt(trimmedPrompt);
  };

  const onTextareaKeyDown = (
    event: ReactKeyboardEvent<HTMLTextAreaElement>,
  ) => {
    if (event.key !== "Enter" || event.shiftKey) return;
    if (!prompt.trim() || isBusy) return;
    event.preventDefault();
    event.currentTarget.form?.requestSubmit();
  };

  const onTileClick = (event: ReactMouseEvent, groupId: string) => {
    event.preventDefault();
    setFocusedPromptIndex(-1);
    if (openGroupId === groupId) {
      closeDropdown();
      return;
    }
    clearDropdownCloseTimer();
    clearPreviewTimer();
    setHoveredPromptIndex(null);
    setPreviewText(null);
    setOpenGroupId(groupId);
    setRenderedGroupId(groupId);
    window.requestAnimationFrame(() => {
      setIsDropdownVisible(true);
    });
  };

  const selectPrompt = async (text: string) => {
    setPrompt(text);
    closeDropdown();
    await submitPrompt(text);
  };

  const onDropdownKeyDown = async (
    event: ReactKeyboardEvent<HTMLDivElement>,
  ) => {
    if (!renderedGroup) return;

    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const count = renderedGroup.prompts.length;
      if (count === 0) return;

      const direction = event.key === "ArrowDown" ? 1 : -1;
      const nextIndex =
        focusedPromptIndex < 0
          ? 0
          : (focusedPromptIndex + direction + count) % count;
      setFocusedPromptIndex(nextIndex);
      applyPreview(renderedGroup.prompts[nextIndex].text);
      dropdownItemRefs.current[nextIndex]?.focus();
      return;
    }

    if (event.key === "Enter" && focusedPromptIndex >= 0) {
      event.preventDefault();
      const selectedPrompt = renderedGroup.prompts[focusedPromptIndex];
      await selectPrompt(selectedPrompt.text);
      return;
    }

    if (event.key === "Escape") {
      event.preventDefault();
      closeDropdown();
      tileRefs.current[renderedGroup.id]?.focus();
    }
  };

  const shouldShowPreviewPlaceholder =
    !prompt.trim() && Boolean(displayedPreviewText);
  const placeholder = shouldShowPreviewPlaceholder ? "" : DEFAULT_PLACEHOLDER;

  return (
    <section className="relative h-screen overflow-y-auto bg-canvas px-6 text-content">
      <div
        className="mx-auto flex h-full w-full max-w-5xl -translate-y-20 flex-col items-center justify-center"
        ref={containerRef}
      >
        <div className="w-full max-w-3xl text-center">
          <h1 className="text-4xl font-semibold tracking-tight text-content sm:text-5xl">
            Welcome to <span className="text-primary">Alpha Agents</span>
          </h1>
          <p className="mx-auto mt-4 max-w-2xl text-sm text-content-secondary sm:text-base">
            Turn plain-English ideas into structured quant workflows, backtests,
            and insights.
          </p>
        </div>

        <form onSubmit={onSubmit} className="mt-8 w-full max-w-2xl">
          <div className="rounded-2xl border border-border-strong bg-surface/90 p-3 shadow-popover">
            <div className="relative">
              <textarea
                value={prompt}
                onChange={(event) => {
                  const nextValue = event.target.value;
                  setPrompt(nextValue);
                  if (nextValue.trim()) {
                    clearPreviewTimer();
                    setPreviewText(null);
                  }
                }}
                onFocus={() => closeDropdown()}
                onKeyDown={onTextareaKeyDown}
                rows={2}
                placeholder={placeholder}
                className="relative z-10 w-full resize-none bg-transparent px-2 py-1 text-base text-content placeholder:text-content-muted focus:outline-none"
              />
              <p
                aria-hidden="true"
                className={`pointer-events-none absolute left-2 top-1 z-0 text-base text-content-muted transition-opacity duration-200 ${
                  shouldShowPreviewPlaceholder && isPreviewVisible
                    ? "opacity-100"
                    : "opacity-0"
                }`}
              >
                {displayedPreviewText ?? ""}
              </p>
            </div>
            <div className="mt-2 flex justify-end px-1 pb-1">
              <Button
                type="submit"
                disabled={isBusy || !prompt.trim()}
                aria-label="Submit request"
              >
                Send
              </Button>
            </div>
          </div>
        </form>

        <div className="relative mt-6 w-full max-w-3xl min-h-[44px]">
          <div className="flex flex-wrap items-center justify-center gap-2.5">
            {suggestionGroups.map((group) => {
              const isOpen = openGroupId === group.id;
              return (
                <button
                  key={group.id}
                  type="button"
                  ref={(node) => {
                    tileRefs.current[group.id] = node;
                  }}
                  onClick={(event) => onTileClick(event, group.id)}
                  aria-expanded={isOpen}
                  aria-controls={`${group.id}-menu`}
                  className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2 text-sm font-medium transition ${
                    isOpen
                      ? "border-primary-border bg-primary-soft text-primary-hover"
                      : "border-border-strong bg-surface/70 text-content-strong hover:border-primary-border hover:bg-primary-soft"
                  }`}
                >
                  <span className="text-content-tertiary">
                    {renderGroupIcon(group.icon)}
                  </span>
                  <span>{group.label}</span>
                </button>
              );
            })}
          </div>

          {renderedGroup ? (
            <div
              id={`${renderedGroup.id}-menu`}
              ref={dropdownPanelRef}
              role="menu"
              onKeyDown={onDropdownKeyDown}
              onMouseLeave={() => {
                setHoveredPromptIndex(null);
                if (!prompt.trim()) schedulePreview(null);
              }}
              className={`absolute left-1/2 top-0 z-20 w-[80%] -translate-x-1/2 rounded-2xl border border-border-strong bg-surface p-4 shadow-popover transition-all duration-200 ease-out ${
                isDropdownVisible
                  ? "translate-y-0 scale-100 opacity-100"
                  : "pointer-events-none -translate-y-1 scale-[0.98] opacity-0"
              }`}
            >
              <div className="mb-3 flex items-center justify-between pb-1">
                <button
                  type="button"
                  onClick={closeDropdown}
                  aria-label={`Close ${renderedGroup.label} suggestions`}
                  className="flex w-full cursor-pointer items-center gap-2 rounded-md py-1 text-left text-sm font-semibold text-content-strong"
                >
                  <span className="text-content-tertiary">
                    {renderGroupIcon(renderedGroup.icon)}
                  </span>
                  <span>{renderedGroup.label}</span>
                </button>
                <button
                  type="button"
                  onClick={closeDropdown}
                  aria-label="Close suggestions"
                  className="cursor-pointer rounded-md p-1.5 text-content-tertiary transition hover:bg-surface-subtle hover:text-content"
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
              <div>
                {renderedGroup.prompts.map((item, index) => (
                  <div key={`${renderedGroup.id}-${item.label}`}>
                    {index > 0 ? (
                      <div
                        className={`mx-2 h-px bg-border-strong transition-opacity ${
                          hoveredPromptIndex === index ||
                          hoveredPromptIndex === index - 1
                            ? "opacity-0"
                            : "opacity-100"
                        }`}
                      />
                    ) : null}
                    <button
                      type="button"
                      role="menuitem"
                      ref={(node) => {
                        dropdownItemRefs.current[index] = node;
                      }}
                      onMouseEnter={() => {
                        setHoveredPromptIndex(index);
                        applyPreview(item.text);
                      }}
                      onMouseLeave={() => {
                        setHoveredPromptIndex((currentIndex) =>
                          currentIndex === index ? null : currentIndex,
                        );
                        if (!prompt.trim()) schedulePreview(null);
                      }}
                      onFocus={() => {
                        setFocusedPromptIndex(index);
                        setHoveredPromptIndex(index);
                        applyPreview(item.text);
                      }}
                      onClick={() => {
                        void selectPrompt(item.text);
                      }}
                      className={`w-full cursor-pointer rounded-lg px-2 py-2.5 text-left text-sm transition ${
                        focusedPromptIndex === index ||
                        hoveredPromptIndex === index
                          ? "bg-surface-subtle/80 text-content"
                          : "text-content-secondary hover:bg-surface-subtle/60 hover:text-content"
                      }`}
                    >
                      {item.label}
                    </button>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}
