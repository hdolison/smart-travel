import { create } from 'zustand'
import type { UiMessage } from './types'

export interface LiveStream {
  streamId: string
  conversationId: number | null
  assistantDbId: number | null
  assistant: UiMessage
  streaming: boolean
}

interface LiveStreamStore {
  live: LiveStream | null
  start: (streamId: string, conversationId: number | null, assistant: UiMessage) => void
  bind: (streamId: string, conversationId: number, assistantDbId: number) => void
  update: (streamId: string, updater: (message: UiMessage) => UiMessage) => void
  finish: (streamId: string) => void
  clear: () => void
}

export const useLiveStreamStore = create<LiveStreamStore>()((set) => ({
  live: null,
  start: (streamId, conversationId, assistant) => set({
    live: { streamId, conversationId, assistantDbId: null, assistant, streaming: true },
  }),
  bind: (streamId, conversationId, assistantDbId) => set((state) => {
    if (!state.live || state.live.streamId !== streamId) {
      return state
    }
    return {
      live: {
        ...state.live,
        conversationId,
        assistantDbId,
        assistant: { ...state.live.assistant, id: `db-${assistantDbId}` },
      },
    }
  }),
  update: (streamId, updater) => set((state) => {
    if (!state.live || state.live.streamId !== streamId) {
      return state
    }
    return { live: { ...state.live, assistant: updater(state.live.assistant) } }
  }),
  finish: (streamId) => set((state) => {
    if (!state.live || state.live.streamId !== streamId) {
      return state
    }
    return { live: { ...state.live, streaming: false } }
  }),
  clear: () => set({ live: null }),
}))

let activeController: AbortController | null = null

export function setActiveController(controller: AbortController) {
  activeController = controller
}

export function clearActiveController(controller: AbortController) {
  if (activeController === controller) {
    activeController = null
  }
}

export function abortActiveStream() {
  activeController?.abort()
  activeController = null
}

export function mergeLiveMessage(
  messages: UiMessage[],
  live: LiveStream | null,
  conversationId: number | null,
): UiMessage[] {
  if (!live || live.conversationId !== conversationId) {
    return messages
  }
  const assistant = live.assistantDbId != null
    ? { ...live.assistant, id: `db-${live.assistantDbId}` }
    : live.assistant
  const index = messages.findIndex(
    (item) => item.id === assistant.id || item.id === live.assistant.id,
  )
  if (index < 0) {
    return [...messages, assistant]
  }
  return messages.map((item, itemIndex) => (itemIndex === index ? assistant : item))
}
