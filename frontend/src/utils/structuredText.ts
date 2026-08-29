/** Parse strict JSON text without throwing. */
export function parseJsonText(value: string | null): unknown | null {
  if (!value) return null
  const trimmed = value.trim()
  if (!trimmed.startsWith('{') && !trimmed.startsWith('[')) return null

  try {
    return JSON.parse(trimmed) as unknown
  } catch {
    return null
  }
}

/**
 * Parse tool output that may use Python-style literals. This is intentionally
 * best-effort: unstructured prose and ambiguous quoted strings remain text.
 */
export function parseJsonLikeText(value: string | null): unknown | null {
  const json = parseJsonText(value)
  if (json !== null || !value) return json

  const trimmed = value.trim()
  if (!trimmed.startsWith('{') && !trimmed.startsWith('[')) return null

  try {
    return JSON.parse(
      trimmed
        .replace(/\bNone\b/g, 'null')
        .replace(/\bTrue\b/g, 'true')
        .replace(/\bFalse\b/g, 'false')
        .replace(/'/g, '"'),
    ) as unknown
  } catch {
    return null
  }
}
