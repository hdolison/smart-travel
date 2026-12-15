import { ArrowLeftOutlined, ReloadOutlined } from '@ant-design/icons'
import { App, Button, Empty, Segmented, Spin, Table, Tag, Timeline, Tooltip } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import dayjs from 'dayjs'
import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../../../shared/api/http'
import { useAuthStore } from '../../../shared/store/auth'
import { listHistoryDocuments, listUploadHistory } from '../api'
import type { KnowledgeEvent, KnowledgeHistoryDocument } from '../types'

const PAGE_SIZE = 10

function statusColor(status: string) {
  const normalized = status.toUpperCase()
  if (normalized === 'FAILED' || normalized === 'ERROR') {
    return 'error'
  }
  if (normalized === 'OK' || normalized === 'READY' || normalized === 'SUCCESS') {
    return 'success'
  }
  return 'processing'
}

function documentStatus(doc: KnowledgeHistoryDocument) {
  if (doc.latestStatus === 'FAILED' || doc.latestStatus === 'ERROR') {
    return { label: '失败', color: 'error' as const }
  }
  if (doc.latestStage === 'DELETED') {
    return { label: '已删除', color: 'default' as const }
  }
  if (doc.latestStage === 'READY') {
    return { label: '就绪', color: 'success' as const }
  }
  if (doc.latestStatus === 'OK') {
    return { label: doc.latestStage, color: 'processing' as const }
  }
  return { label: doc.latestStatus, color: statusColor(doc.latestStatus) }
}

export function HistoryPanel() {
  const { message } = App.useApp()
  const unlimited = useAuthStore((state) => state.quota?.unlimited ?? false)
  const [scope, setScope] = useState<'mine' | 'all'>('mine')
  const [page, setPage] = useState(1)
  const [documents, setDocuments] = useState<KnowledgeHistoryDocument[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [selectedDoc, setSelectedDoc] = useState<KnowledgeHistoryDocument | null>(null)
  const [detailEvents, setDetailEvents] = useState<KnowledgeEvent[]>([])
  const [detailLoading, setDetailLoading] = useState(false)
  const [reloadToken, setReloadToken] = useState(0)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const result = await listHistoryDocuments(scope, { page, size: PAGE_SIZE })
      setDocuments(result.items)
      setTotal(result.total)
    } catch (ex) {
      message.error(ex instanceof ApiError ? ex.message : '加载上传历史失败')
    } finally {
      setLoading(false)
    }
  }, [message, page, scope])

  useEffect(() => {
    if (!unlimited && scope === 'all') {
      setScope('mine')
      return
    }
    void load()
  }, [load, scope, unlimited])

  useEffect(() => {
    if (!selectedDoc) {
      setDetailEvents([])
      return
    }
    let cancelled = false
    setDetailLoading(true)
    listUploadHistory(scope, { documentId: selectedDoc.documentId, size: 200 })
      .then((result) => {
        if (!cancelled) {
          setDetailEvents(result.items)
        }
      })
      .catch((ex) => {
        if (!cancelled) {
          message.error(ex instanceof ApiError ? ex.message : '加载文档轨迹失败')
        }
      })
      .finally(() => {
        if (!cancelled) {
          setDetailLoading(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [message, reloadToken, scope, selectedDoc])

  const refresh = () => {
    void load()
    if (selectedDoc) {
      setReloadToken((value) => value + 1)
    }
  }

  const listColumns: ColumnsType<KnowledgeHistoryDocument> = [
    {
      title: '文档',
      dataIndex: 'fileName',
      key: 'fileName',
      ellipsis: true,
      render: (value: string, doc) => (
        <div className="knowledge-history-doc">
          <span className="knowledge-history-doc-name">{value}</span>
          <span className="knowledge-history-doc-id">#{doc.documentId}</span>
        </div>
      ),
    },
    ...(scope === 'all'
      ? [
          {
            title: '用户',
            dataIndex: 'userId',
            key: 'userId',
            width: 96,
            ellipsis: true,
          },
        ]
      : []),
    {
      title: '最近状态',
      key: 'status',
      width: 100,
      render: (_: unknown, doc) => {
        const status = documentStatus(doc)
        return <Tag color={status.color}>{status.label}</Tag>
      },
    },
    {
      title: '轨迹',
      key: 'events',
      width: 72,
      render: (_: unknown, doc) => `${doc.eventCount} 条`,
    },
    {
      title: '最近更新',
      dataIndex: 'latestAt',
      key: 'latestAt',
      width: 128,
      render: (value: string) => (value ? dayjs(value).format('MM-DD HH:mm:ss') : '—'),
    },
  ]

  return (
    <div className="knowledge-history-panel">
      <div className="knowledge-history-head">
        {selectedDoc ? (
          <Button
            type="text"
            size="small"
            icon={<ArrowLeftOutlined />}
            onClick={() => setSelectedDoc(null)}
          >
            返回文档列表
          </Button>
        ) : (
          <Segmented<'mine' | 'all'>
            value={scope}
            onChange={(value) => {
              setSelectedDoc(null)
              setPage(1)
              setScope(value)
            }}
            options={[
              { label: '我的上传', value: 'mine' },
              ...(unlimited ? [{ label: '全部用户', value: 'all' as const }] : []),
            ]}
          />
        )}
        <Tooltip title="刷新">
          <Button
            type="text"
            icon={<ReloadOutlined />}
            loading={loading || detailLoading}
            onClick={refresh}
          />
        </Tooltip>
      </div>

      {selectedDoc ? (
        <div className="knowledge-history-detail">
          <div className="knowledge-history-detail-title">
            <span className="knowledge-history-doc-name">{selectedDoc.fileName}</span>
            <span className="knowledge-history-doc-meta">
              #{selectedDoc.documentId} · {selectedDoc.userId} · {detailEvents.length} 条轨迹
            </span>
          </div>
          <Spin spinning={detailLoading}>
            {detailEvents.length === 0 && !detailLoading ? (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="该文档暂无链路记录"
              />
            ) : (
              <Timeline
                className="knowledge-history-timeline"
                items={detailEvents
                  .slice()
                  .reverse()
                  .map((event) => ({
                    color:
                      event.status === 'FAILED' || event.status === 'ERROR'
                        ? 'red'
                        : event.status === 'OK'
                          ? 'green'
                          : 'blue',
                    children: (
                      <div className="knowledge-history-event">
                        <div className="knowledge-history-event-head">
                          <Tag color={statusColor(event.status)}>{event.status}</Tag>
                          <span className="knowledge-history-stage">{event.stage}</span>
                          {event.attempt > 0 ? (
                            <span className="knowledge-history-muted">
                              第 {event.attempt} 次
                            </span>
                          ) : null}
                          <span className="knowledge-history-muted knowledge-history-time">
                            {dayjs(event.occurredAt).format('MM-DD HH:mm:ss')}
                          </span>
                        </div>
                        {event.message ? (
                          <div className="knowledge-history-message">{event.message}</div>
                        ) : null}
                        {event.traceId ? (
                          <div className="knowledge-trace">{event.traceId}</div>
                        ) : null}
                      </div>
                    ),
                  }))}
              />
            )}
          </Spin>
        </div>
      ) : (
        <Table<KnowledgeHistoryDocument>
          rowKey={(doc) => String(doc.documentId)}
          size="small"
          loading={loading}
          dataSource={documents}
          pagination={{
            current: page,
            pageSize: PAGE_SIZE,
            total,
            showSizeChanger: false,
            showTotal: (count) => `共 ${count} 个文档`,
            onChange: setPage,
          }}
          locale={{ emptyText: '暂无上传记录' }}
          onRow={(doc) => ({
            onClick: () => setSelectedDoc(doc),
            style: { cursor: 'pointer' },
          })}
          columns={listColumns}
        />
      )}
    </div>
  )
}
