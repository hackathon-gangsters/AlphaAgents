import { env } from '@/config/env'
import type { StreamEvent } from '@/types/api'

type EventHandler = (event: StreamEvent) => void
type DisconnectHandler = () => void

const MAX_RECONNECT_DELAY_MS = 16_000
const INITIAL_RECONNECT_DELAY_MS = 1_000

function deriveWsUrl(): string {
  const baseUrl = env.apiBaseUrl.replace(/\/$/, '')
  const wsPath = '/api/chat/ws'
  const wsProtocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
  const wsOrigin = `${wsProtocol}://${window.location.host}`

  if (!baseUrl || baseUrl === '/api') {
    return `${wsOrigin}${wsPath}`
  }

  if (baseUrl.startsWith('http://') || baseUrl.startsWith('https://')) {
    const wsBase = baseUrl.replace(/^http/, 'ws')
    if (wsBase.endsWith('/api')) return `${wsBase}/chat/ws`
    return `${wsBase}${wsPath}`
  }

  if (baseUrl.startsWith('/')) {
    if (wsPath === baseUrl || wsPath.startsWith(`${baseUrl}/`)) return `${wsOrigin}${wsPath}`
    return `${wsOrigin}${baseUrl}${wsPath}`
  }

  return `${wsOrigin}${wsPath}`
}

export class WsClient {
  private ws: WebSocket | null = null
  private handler: EventHandler | null = null
  private disconnectHandler: DisconnectHandler | null = null
  private reconnectDelay = INITIAL_RECONNECT_DELAY_MS
  private shouldReconnect = true

  connect(onEvent: EventHandler): void {
    this.handler = onEvent
    this.shouldReconnect = true
    this.open()
  }

  setHandler(onEvent: EventHandler): void {
    this.handler = onEvent
  }

  onDisconnect(handler: DisconnectHandler): void {
    this.disconnectHandler = handler
  }

  send(sessionId: string, message: string): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      throw new Error('WebSocket is not connected')
    }
    this.ws.send(JSON.stringify({ type: 'chat', session_id: sessionId, message }))
  }

  close(): void {
    this.shouldReconnect = false
    this.handler = null
    this.disconnectHandler = null
    this.ws?.close()
    this.ws = null
  }

  get connected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN
  }

  private open(): void {
    this.ws = new WebSocket(deriveWsUrl())

    this.ws.onopen = () => {
      this.reconnectDelay = INITIAL_RECONNECT_DELAY_MS
    }

    this.ws.onmessage = (msg) => {
      try {
        const event = JSON.parse(msg.data as string) as StreamEvent
        this.handler?.(event)
      } catch {
        /* ignore malformed frames */
      }
    }

    this.ws.onclose = () => {
      this.disconnectHandler?.()
      this.disconnectHandler = null
      if (!this.shouldReconnect) return
      setTimeout(() => this.open(), this.reconnectDelay)
      this.reconnectDelay = Math.min(this.reconnectDelay * 2, MAX_RECONNECT_DELAY_MS)
    }

    this.ws.onerror = () => {
      this.ws?.close()
    }
  }
}

export const wsClient = new WsClient()
