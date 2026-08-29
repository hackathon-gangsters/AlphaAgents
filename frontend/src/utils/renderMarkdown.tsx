import type { ReactNode } from 'react'

type MessageBlock =
  | { type: 'paragraph'; lines: string[] }
  | { type: 'list'; items: string[] }
  | { type: 'code'; language: string; code: string }
  | { type: 'heading'; level: number; text: string }

export function parseMessageBlocks(text: string): MessageBlock[] {
  const blocks: MessageBlock[] = []
  const lines = text.split('\n')

  let paragraphLines: string[] = []
  let listItems: string[] = []
  let isInCodeBlock = false
  let codeLanguage = ''
  let codeLines: string[] = []

  const flushParagraph = () => {
    if (paragraphLines.length) {
      blocks.push({ type: 'paragraph', lines: paragraphLines })
      paragraphLines = []
    }
  }

  const flushList = () => {
    if (listItems.length) {
      blocks.push({ type: 'list', items: listItems })
      listItems = []
    }
  }

  const flushCode = () => {
    blocks.push({ type: 'code', language: codeLanguage, code: codeLines.join('\n') })
    isInCodeBlock = false
    codeLanguage = ''
    codeLines = []
  }

  for (const rawLine of lines) {
    const line = rawLine.trimEnd()
    const trimmed = line.trim()

    if (isInCodeBlock) {
      if (trimmed.startsWith('```')) {
        flushCode()
      } else {
        codeLines.push(rawLine)
      }
      continue
    }

    if (trimmed.startsWith('```')) {
      flushParagraph()
      flushList()
      isInCodeBlock = true
      codeLanguage = trimmed.slice(3).trim()
      continue
    }

    if (!trimmed) {
      flushParagraph()
      flushList()
      continue
    }

    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)/)
    if (headingMatch) {
      flushParagraph()
      flushList()
      blocks.push({ type: 'heading', level: headingMatch[1].length, text: headingMatch[2] })
      continue
    }

    if (trimmed.startsWith('- ')) {
      flushParagraph()
      listItems.push(trimmed.slice(2).trim())
      continue
    }

    flushList()
    paragraphLines.push(trimmed)
  }

  flushParagraph()
  flushList()
  if (isInCodeBlock) flushCode()
  return blocks
}

export function renderInlineMarkdown(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*)/g)
  return parts.map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={`${part}-${index}`} className="font-semibold text-content">
          {part.slice(2, -2)}
        </strong>
      )
    }
    return <span key={`${part}-${index}`}>{part}</span>
  })
}

export function renderMarkdownBody(text: string): ReactNode {
  const blocks = parseMessageBlocks(text)

  return blocks.map((block, blockIndex) => {
    if (block.type === 'heading') {
      const Tag = `h${Math.min(block.level, 4)}` as 'h1' | 'h2' | 'h3' | 'h4'
      const sizes: Record<string, string> = {
        h1: 'text-lg font-bold',
        h2: 'text-base font-semibold',
        h3: 'text-sm font-semibold',
        h4: 'text-sm font-medium',
      }
      return (
        <Tag key={`heading-${blockIndex}`} className={`${sizes[Tag]} mt-4 mb-2 text-content`}>
          {renderInlineMarkdown(block.text)}
        </Tag>
      )
    }

    if (block.type === 'list') {
      return (
        <ul key={`list-${blockIndex}`} className="list-disc space-y-1 pl-5">
          {block.items.map((item, itemIndex) => (
            <li key={`item-${blockIndex}-${itemIndex}`}>{renderInlineMarkdown(item)}</li>
          ))}
        </ul>
      )
    }

    if (block.type === 'code') {
      return (
        <div key={`code-${blockIndex}`} className="space-y-1">
          {block.language ? (
            <p className="text-[10px] uppercase tracking-[0.12em] text-content-muted/90">{block.language}</p>
          ) : null}
          <pre className="overflow-x-auto rounded-lg border border-border bg-canvas px-3 py-2.5 text-[12.5px] leading-relaxed text-content-secondary">
            <code className="font-mono">{block.code}</code>
          </pre>
        </div>
      )
    }

    return (
      <p key={`paragraph-${blockIndex}`} className="whitespace-pre-wrap leading-relaxed">
        {renderInlineMarkdown(block.lines.join('\n'))}
      </p>
    )
  })
}
