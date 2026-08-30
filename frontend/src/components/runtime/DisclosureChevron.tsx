interface DisclosureChevronProps {
  expanded?: boolean
  flush?: boolean
  scope?: 'default' | 'outer'
}

export function DisclosureChevron({ expanded = false, flush = false, scope = 'default' }: DisclosureChevronProps) {
  const stateClass = scope === 'outer'
    ? 'group-hover/outer:text-content-secondary group-open/outer:rotate-180'
    : 'group-hover:text-content-secondary group-open:rotate-180'
  const surfaceClass = scope === 'outer'
    ? 'group-hover/outer:border-border-strong group-hover/outer:bg-surface-subtle'
    : 'group-hover:border-border-strong group-hover:bg-surface-subtle'

  return (
    <span
      aria-hidden="true"
      className={`inline-flex shrink-0 items-center justify-center text-content-muted transition duration-200 ${stateClass} ${flush ? 'size-4' : `size-7 rounded-full border border-border bg-surface shadow-sm ${surfaceClass}`} ${expanded ? 'rotate-180' : ''}`}
    >
      <svg viewBox="0 0 20 20" fill="none" className={flush ? 'size-3.5' : 'size-4'} aria-hidden="true">
        <path
          d="m6.25 8 3.75 3.75L13.75 8"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  )
}
