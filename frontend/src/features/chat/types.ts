import type {
  ButlerStatusPayload,
  ChatMode,
  KnowledgeCitation,
  MessageDto,
  ToolTrace,
} from '../../shared/api/types'

export interface UiMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  thinking: string
  modes: ChatMode[]
  tools: ToolTrace[]
  citations: KnowledgeCitation[]
  status: 'streaming' | 'done' | 'error' | 'stopped'
  error?: string
  butler?: ButlerStatusPayload | null
}

export function fromDto(message: MessageDto): UiMessage {
  return {
    id: `db-${message.id}`,
    role: message.role,
    content: message.content,
    thinking: message.thinking || '',
    modes: message.modes,
    tools: parseTools(message.toolCalls),
    citations: parseCitations(message.citations),
    status:
      message.status === 'ERROR'
        ? 'error'
        : message.status === 'PARTIAL'
          ? 'stopped'
          : message.status === 'STREAMING'
            ? 'done'
            : 'done',
  }
}

export function parseCitations(raw: string | null): KnowledgeCitation[] {
  if (!raw) {
    return []
  }
  try {
    const parsed = JSON.parse(raw) as KnowledgeCitation[]
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export function parseTools(raw: string | null): ToolTrace[] {
  if (!raw) {
    return []
  }
  try {
    const parsed = JSON.parse(raw) as ToolTrace[]
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}
