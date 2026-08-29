import type { TextareaHTMLAttributes } from 'react'

export function TextArea({ className = '', ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={`resize-none rounded-xl border border-border-strong bg-surface text-content placeholder:text-content-muted outline-none transition focus:border-primary focus:ring-2 focus:ring-primary-border ${className}`}
      {...props}
    />
  )
}
