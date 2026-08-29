import type { ReactNode } from 'react'
import { DisclosureChevron } from './DisclosureChevron'

interface DisclosureSummaryProps {
  children: ReactNode
  trailing?: ReactNode
  className?: string
}

export function DisclosureSummary({ children, trailing, className = '' }: DisclosureSummaryProps) {
  return (
    <summary
      className={`flex cursor-pointer list-none items-center justify-between gap-4 marker:hidden ${className}`}
    >
      {children}
      <span className="flex shrink-0 items-center gap-2">
        {trailing}
        <DisclosureChevron />
      </span>
    </summary>
  )
}
