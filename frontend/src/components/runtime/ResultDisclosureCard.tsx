import type { ReactNode } from 'react'
import { DisclosureChevron } from './DisclosureChevron'

type ResultDisclosureIcon = 'risk' | 'implementation' | 'diagnostics'

interface ResultDisclosureCardProps {
  title: string
  icon: ResultDisclosureIcon
  children: ReactNode
  className?: string
  contentClassName?: string
}

function DisclosureIcon({ icon }: { icon: ResultDisclosureIcon }) {
  if (icon === 'risk') {
    return (
      <svg viewBox="0 0 20 20" fill="none" className="size-4" aria-hidden="true">
        <path d="M10 2.8 17 15H3l7-12.2Z" stroke="currentColor" strokeWidth="1.55" strokeLinejoin="round" />
        <path d="M10 7.1v3.9M10 13.4v.1" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" />
      </svg>
    )
  }

  if (icon === 'implementation') {
    return (
      <svg viewBox="0 0 20 20" fill="none" className="size-4" aria-hidden="true">
        <path d="m7.2 6.1-3.8 3.9 3.8 3.9M12.8 6.1l3.8 3.9-3.8 3.9M11.2 4.4 8.8 15.6" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    )
  }

  return (
    <svg viewBox="0 0 20 20" fill="none" className="size-4" aria-hidden="true">
      <path d="M3.5 15.5h13M5.3 13V9.6M10 13V5.2M14.7 13V7.4" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" />
    </svg>
  )
}

export function ResultDisclosureCard({
  title,
  icon,
  children,
  className = '',
  contentClassName = '',
}: ResultDisclosureCardProps) {
  return (
    <details className={`group overflow-hidden rounded-xl border border-primary-border bg-primary-soft/45 transition-colors ${className}`}>
      <summary className="flex cursor-pointer list-none px-3.5 py-3 marker:hidden transition-colors hover:bg-surface/55 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-focus">
        <span className="flex min-w-0 items-center gap-2 text-content-secondary">
          <span className="inline-flex size-4 shrink-0 items-center justify-center text-primary">
            <DisclosureIcon icon={icon} />
          </span>
          <span className="min-w-0 text-sm font-semibold leading-5">{title}</span>
          <DisclosureChevron flush />
        </span>
      </summary>
      <div className={`border-t border-border/80 bg-surface px-3.5 py-4 ${contentClassName}`}>
        {children}
      </div>
    </details>
  )
}
