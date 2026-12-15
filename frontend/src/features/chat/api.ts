import { postStream, requestJson } from '../../shared/api/http'
import type {
  AgentDeltaPayload,
  ButlerStatusPayload,
  ChatRequestBody,
  ConversationGroup,
  ConversationSummary,
  MessageDto,
  PageResponse,
  QuotaView,
  StreamMeta,
  StreamUsage,
  ToolTrace,
  KnowledgeCitation,
} from '../../shared/api/types'

export function listConversations() {
  return requestJson<PageResponse<ConversationSummary>>('/api/v1/conversations?page=1&size=50')
}

export function loadMessages(conversationId: number) {
  return requestJson<PageResponse<MessageDto>>(
    `/api/v1/conversations/${conversationId}/messages?page=1&size=100`,
  )
}

export function deleteConversation(conversationId: number) {
  return requestJson<void>(`/api/v1/conversations/${conversationId}`, { method: 'DELETE' })
}

export function renameConversation(conversationId: number, title: string) {
  return requestJson<ConversationSummary>(`/api/v1/conversations/${conversationId}/title`, {
    method: 'PATCH',
    body: JSON.stringify({ title }),
  })
}

export function moveConversation(conversationId: number, groupId: number | null) {
  return requestJson<ConversationSummary>(`/api/v1/conversations/${conversationId}/group`, {
    method: 'PATCH',
    body: JSON.stringify({ groupId }),
  })
}

export function listConversationGroups() {
  return requestJson<ConversationGroup[]>('/api/v1/conversations/groups')
}

export function createConversationGroup(name: string) {
  return requestJson<ConversationGroup>('/api/v1/conversations/groups', {
    method: 'POST',
    body: JSON.stringify({ name }),
  })
}

export function renameConversationGroup(groupId: number, name: string) {
  return requestJson<ConversationGroup>(`/api/v1/conversations/groups/${groupId}`, {
    method: 'PATCH',
    body: JSON.stringify({ name }),
  })
}

export function deleteConversationGroup(groupId: number) {
  return requestJson<void>(`/api/v1/conversations/groups/${groupId}`, { method: 'DELETE' })
}

export interface StreamHandlers {
  onMeta?: (meta: StreamMeta) => void
  onDelta?: (channel: 'thinking' | 'answer', text: string) => void
  onToolStart?: (trace: ToolTrace) => void
  onToolEnd?: (trace: ToolTrace) => void
  onAgentStart?: (trace: ToolTrace) => void
  onAgentDelta?: (payload: AgentDeltaPayload) => void
  onAgentEnd?: (trace: ToolTrace) => void
  onButlerStatus?: (payload: ButlerStatusPayload) => void
  onCitations?: (citations: KnowledgeCitation[]) => void
  onUsage?: (usage: StreamUsage & { quota: QuotaView | null }) => void
  onDone?: (payload: { finishReason: string; messageId: number }) => void
  onError?: (payload: { code: string; message: string; traceId?: string }) => void
  onQuotaExceeded?: (payload: { used: number; limit: number; message: string }) => void
}

export async function streamChat(
  body: ChatRequestBody,
  signal: AbortSignal,
  handlers: StreamHandlers,
): Promise<void> {
  const response = await postStream('/api/v1/chat/stream', body, signal)
  if (!response.body) {
    throw new Error('浏览器不支持流式响应')
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  const dispatch = (block: string) => {
    let event = 'message'
    const dataLines: string[] = []
    for (const rawLine of block.split('\n')) {
      const line = rawLine.replace(/\r$/, '')
      if (!line || line.startsWith(':')) {
        continue
      }
      if (line.startsWith('event:')) {
        event = line.slice(6).trim()
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart())
      }
    }
    if (dataLines.length === 0) {
      return
    }
    let data: unknown
    try {
      data = JSON.parse(dataLines.join('\n'))
    } catch {
      return
    }
    handleEvent(event, data, handlers)
  }

  while (true) {
    const { done, value } = await reader.read()
    if (done) {
      break
    }
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
    let separator = buffer.indexOf('\n\n')
    while (separator >= 0) {
      dispatch(buffer.slice(0, separator))
      buffer = buffer.slice(separator + 2)
      separator = buffer.indexOf('\n\n')
    }
  }
  buffer += decoder.decode()
  if (buffer.trim()) {
    dispatch(buffer)
  }
}

function handleEvent(event: string, data: unknown, handlers: StreamHandlers) {
  switch (event) {
    case 'meta':
      handlers.onMeta?.(data as StreamMeta)
      break
    case 'delta': {
      const payload = data as { channel: 'thinking' | 'answer'; text: string }
      handlers.onDelta?.(payload.channel, payload.text)
      break
    }
    case 'tool_start':
      handlers.onToolStart?.(data as ToolTrace)
      break
    case 'tool_end':
      handlers.onToolEnd?.(data as ToolTrace)
      break
    case 'agent_start':
      handlers.onAgentStart?.(data as ToolTrace)
      break
    case 'agent_delta':
      handlers.onAgentDelta?.(data as AgentDeltaPayload)
      break
    case 'agent_end':
      handlers.onAgentEnd?.(data as ToolTrace)
      break
    case 'butler_status':
      handlers.onButlerStatus?.(data as ButlerStatusPayload)
      break
    case 'citations':
      handlers.onCitations?.(data as KnowledgeCitation[])
      break
    case 'usage':
      handlers.onUsage?.(data as StreamUsage)
      break
    case 'done':
      handlers.onDone?.(data as { finishReason: string; messageId: number })
      break
    case 'error':
      handlers.onError?.(data as { code: string; message: string; traceId?: string })
      break
    case 'quota_exceeded':
      handlers.onQuotaExceeded?.(data as { used: number; limit: number; message: string })
      break
    default:
      break
  }
}
