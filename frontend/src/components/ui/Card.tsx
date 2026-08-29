import type { HTMLAttributes } from 'react'

type CardTone = 'default' | 'subtle'

const TONE_CLASS: Record<CardTone, string> = {
  default: 'border-border bg-surface shadow-card',
  subtle: 'border-border bg-surface-subtle/60',
}

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  tone?: CardTone
}

export function Card({ className = '', tone = 'default', ...props }: CardProps) {
  return <div className={`rounded-xl border ${TONE_CLASS[tone]} ${className}`} {...props} />
}
