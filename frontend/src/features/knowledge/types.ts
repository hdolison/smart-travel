export type KnowledgeStatus =
  | 'UPLOADED'
  | 'QUEUED'
  | 'PARSING'
  | 'CHUNKING'
  | 'EMBEDDING'
  | 'INDEXING'
  | 'READY'
  | 'FAILED'
  | 'DELETING'
  | 'DELETED'

export interface KnowledgeBase {
  id: number
  name: string
  documentCount: number
  maxDocuments: number
  maxFileBytes: number
  usedBytes: number
  maxTotalBytes: number
  unlimited: boolean
}

export interface KnowledgeDocument {
  id: number
  kbId: number
  fileName: string
  fileExt: string
  mimeType: string
  fileSize: number
  status: KnowledgeStatus
  errorCode: string | null
  errorMessage: string | null
  retryCount: number
  pageCount: number
  chunkCount: number
  imageCount: number
  queuedAt: string | null
  readyAt: string | null
  createdAt: string
  updatedAt: string
}

export interface KnowledgeEvent {
  eventId: string
  documentId: number
  fileName: string | null
  userId: string
  stage: string
  status: string
  attempt: number
  message: string | null
  traceId: string | null
  occurredAt: string
}

export interface KnowledgeHistoryDocument {
  documentId: number
  fileName: string
  userId: string
  latestStage: string
  latestStatus: string
  latestAt: string
  eventCount: number
}
