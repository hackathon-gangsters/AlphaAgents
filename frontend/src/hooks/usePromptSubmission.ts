import { useCallback } from 'react'
import { sendMessageStream } from '@/api/contracts'
import { useUiStore } from '@/store/uiStore'

interface PromptSubmissionResult {
  isBusy: boolean
  submitPrompt: (prompt: string) => Promise<boolean>
}

function sanitizeAssistantMessage(message: string): string {
  const withoutFnCallMarker = message
    .replace(/(^|\n)\s*System:\s*FN_CALL\s*=\s*(?:true|false)\s*(?=\n|$)/gi, '$1')
    .replace(/(^|\n)\s*FN_CALL\s*=\s*(?:true|false)\s*(?=\n|$)/gi, '$1')
    .replace(/(^|\n)\s*System:\s*(?=\n|$)/g, '$1')

  return withoutFnCallMarker.replace(/\n{3,}/g, '\n\n').trim()
}

export function usePromptSubmission(): PromptSubmissionResult {
  const addChatMessage = useUiStore((state) => state.addChatMessage)
  const hasStartedSession = useUiStore((state) => state.hasStartedSession)
  const isBusy = useUiStore((state) => state.isPromptPending)
  const setHasStartedSession = useUiStore((state) => state.setHasStartedSession)
  const setIsPromptPending = useUiStore((state) => state.setIsPromptPending)

  const submitPrompt = useCallback(
    async (prompt: string): Promise<boolean> => {
      const nextPrompt = prompt.trim()
      if (!nextPrompt || isBusy) return false

      setIsPromptPending(true)
      if (!hasStartedSession) {
        setHasStartedSession(true)
      }
      addChatMessage('user', nextPrompt)

      try {
        const result = await sendMessageStream(nextPrompt)
        addChatMessage('assistant', sanitizeAssistantMessage(result.message))
      } catch (error) {
        addChatMessage('assistant', `Request failed: ${(error as Error).message}`)
      } finally {
        setIsPromptPending(false)
      }

      return true
    },
    [addChatMessage, hasStartedSession, isBusy, setHasStartedSession, setIsPromptPending],
  )

  return {
    isBusy,
    submitPrompt,
  }
}
