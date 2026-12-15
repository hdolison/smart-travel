import { requestBlob, requestForm, requestJson } from '../../shared/api/http'
import type { PageResponse } from '../../shared/api/types'
import type {
  KnowledgeBase,
  KnowledgeDocument,
  KnowledgeEvent,
  KnowledgeHistoryDocument,
} from './types'

export function getKnowledgeBase() {
  return requestJson<KnowledgeBase>('/api/v1/knowledge')
}

export function listDocuments(params: {
  page?: number
  size?: number
  status?: string
  keyword?: string
} = {}) {
  const query = new URLSearchParams({
    page: String(params.page ?? 1),
    size: String(params.size ?? 100),
  })
  if (params.status) {
    query.set('status', params.status)
  }
  if (params.keyword) {
    query.set('keyword', params.keyword)
  }
  return requestJson<PageResponse<KnowledgeDocument>>(`/api/v1/knowledge/documents?${query}`)
}

export function uploadDocument(file: File, onProgress?: (percent: number) => void) {
  const form = new FormData()
  form.append('file', file)
  return requestForm<KnowledgeDocument>('/api/v1/knowledge/documents', form).then((document) => {
    onProgress?.(100)
    return document
  })
}

export function deleteDocument(id: number) {
  return requestJson<KnowledgeDocument>(`/api/v1/knowledge/documents/${id}`, {
    method: 'DELETE',
  })
}

export function retryDocument(id: number) {
  return requestJson<KnowledgeDocument>(`/api/v1/knowledge/documents/${id}/retry`, {
    method: 'POST',
  })
}

export function listDocumentEvents(id: number) {
  return requestJson<PageResponse<KnowledgeEvent>>(
    `/api/v1/knowledge/documents/${id}/events?page=1&size=100`,
  )
}

export function listUploadHistory(
  scope: 'mine' | 'all',
  options: { documentId?: number; page?: number; size?: number } = {},
) {
  const query = new URLSearchParams({
    scope,
    page: String(options.page ?? 1),
    size: String(options.size ?? 100),
  })
  if (options.documentId != null) {
    query.set('documentId', String(options.documentId))
  }
  return requestJson<PageResponse<KnowledgeEvent>>(
    `/api/v1/knowledge/upload-history?${query}`,
  )
}

export function listHistoryDocuments(
  scope: 'mine' | 'all',
  options: { page?: number; size?: number } = {},
) {
  const query = new URLSearchParams({
    scope,
    page: String(options.page ?? 1),
    size: String(options.size ?? 10),
  })
  return requestJson<PageResponse<KnowledgeHistoryDocument>>(
    `/api/v1/knowledge/upload-history/documents?${query}`,
  )
}

export function loadImageBlob(imageId: number) {
  return requestBlob(`/api/v1/knowledge/images/${imageId}`)
}
