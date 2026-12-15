export type ChatMode = 'DEEP_THINKING' | 'SMART_SEARCH' | 'SMART_TRAVEL' | 'EXPERT_TEAM' | 'KNOWLEDGE'

export interface Quota {
  userId: string
  used: number
  limit: number
  remaining: number
  whitelisted: boolean
  unlimited: boolean
}

export interface AuthFeatures {
  knowledge: boolean
}

export interface LoginResponse {
  token: string
  expiresIn: number
  userId: string
  quota: Quota
  features: AuthFeatures
}

export interface MeResponse {
  userId: string
  quota: Quota
  features: AuthFeatures
  onboardingSeen: boolean
}

export interface KnowledgeCitation {
  ref: string
  documentId: number
  fileName: string
  pageNo: number | null
  titlePath: string | null
  snippet: string
  imageAssetIds: number[]
  rerankScore: number | null
}

export interface PageResponse<T> {
  page: number
  size: number
  total: number
  items: T[]
}

export interface ConversationSummary {
  id: number
  title: string
  modes: ChatMode[]
  groupId?: number | null
  updatedAt: string
}

export interface ConversationGroup {
  id: number
  name: string
  createdAt: string
}

export interface MessageDto {
  id: number
  seq: number
  role: 'user' | 'assistant'
  content: string
  thinking: string | null
  modes: ChatMode[]
  toolCalls: string | null
  citations: string | null
  totalTokens: number
  status: 'OK' | 'STREAMING' | 'PARTIAL' | 'ERROR'
  createdAt: string
}

export interface TripPlan {
  departureCity?: string
  city?: string
  startDate?: string
  endDate?: string
  travelers?: number
  budget?: string
  pace?: string
  interests?: string[]
}

export interface ChatRequestBody {
  conversationId?: number | null
  modes: ChatMode[]
  message: string
  plan?: TripPlan | null
}

export interface ProblemDetail {
  type?: string
  title?: string
  status?: number
  detail?: string
  instance?: string
  code?: string
  traceId?: string
  errors?: Array<{ field: string; message: string }>
}

export interface ToolTrace {
  tool: string
  args?: string
  ok?: boolean
  ms?: number
  kind?: 'agent' | 'tool' | string
  agent?: string
  label?: string
  task?: string
  index?: number
  total?: number
  status?: string
  output?: string
  thinking?: string
}

export interface AgentDeltaPayload {
  agent: string
  channel: 'thinking' | 'answer'
  text: string
}

export interface ButlerStatusPayload {
  phase: string
  text: string
}

export interface QuotaView {
  used: number
  limit: number
  remaining: number
  unlimited: boolean
}

export interface StreamMeta {
  requestId: string
  conversationId: number
  messageId: number
  modes: ChatMode[]
  model: string
  thinking: boolean
  searchProvider: string
  searchFallback: boolean
  travelKitAvailable: boolean
  knowledgeAvailable: boolean
}

export interface StreamUsage {
  prompt: number
  completion: number
  reasoning: number
  total: number
  source: string
  quota: QuotaView | null
}
