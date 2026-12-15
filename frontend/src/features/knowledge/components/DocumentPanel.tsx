import {
  DeleteOutlined,
  InboxOutlined,
  ReloadOutlined,
  UndoOutlined,
} from '@ant-design/icons'
import { App, Button, Popconfirm, Table, Tag, Tooltip, Upload } from 'antd'
import type { UploadProps } from 'antd'
import dayjs from 'dayjs'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../../../shared/api/http'
import {
  deleteDocument,
  getKnowledgeBase,
  listDocuments,
  retryDocument,
  uploadDocument,
} from '../api'
import type { KnowledgeBase, KnowledgeDocument, KnowledgeStatus } from '../types'

const IN_PROGRESS = new Set<KnowledgeStatus>([
  'UPLOADED',
  'QUEUED',
  'PARSING',
  'CHUNKING',
  'EMBEDDING',
  'INDEXING',
  'DELETING',
])

const STATUS_META: Record<KnowledgeStatus, { color: string; label: string }> = {
  UPLOADED: { color: 'default', label: '已上传' },
  QUEUED: { color: 'processing', label: '排队中' },
  PARSING: { color: 'processing', label: '解析中' },
  CHUNKING: { color: 'processing', label: '切分中' },
  EMBEDDING: { color: 'processing', label: '向量化' },
  INDEXING: { color: 'processing', label: '入库中' },
  READY: { color: 'success', label: '已就绪' },
  FAILED: { color: 'error', label: '失败' },
  DELETING: { color: 'warning', label: '删除中' },
  DELETED: { color: 'default', label: '已删除' },
}

const ALLOWED = ['txt', 'md', 'pdf', 'png', 'jpg', 'jpeg', 'webp', 'gif', 'docx', 'xlsx', 'pptx']

function formatBytes(value: number) {
  if (value < 1024) {
    return `${value} B`
  }
  if (value < 1024 * 1024) {
    return `${(value / 1024).toFixed(1)} KB`
  }
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

export function DocumentPanel() {
  const { message } = App.useApp()
  const [base, setBase] = useState<KnowledgeBase | null>(null)
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([])
  const [loading, setLoading] = useState(false)
  const loadingRef = useRef(false)

  const refresh = useCallback(async (silent = false) => {
    if (loadingRef.current) {
      return
    }
    loadingRef.current = true
    if (!silent) {
      setLoading(true)
    }
    try {
      const [baseInfo, page] = await Promise.all([getKnowledgeBase(), listDocuments()])
      setBase(baseInfo)
      setDocuments(page.items)
    } catch (ex) {
      if (!silent) {
        message.error(ex instanceof ApiError ? ex.message : '加载知识库失败')
      }
    } finally {
      loadingRef.current = false
      setLoading(false)
    }
  }, [message])

  useEffect(() => {
    void refresh()
  }, [refresh])

  useEffect(() => {
    if (!documents.some((document) => IN_PROGRESS.has(document.status))) {
      return
    }
    const timer = window.setInterval(() => void refresh(true), 2500)
    return () => window.clearInterval(timer)
  }, [documents, refresh])

  const customRequest: UploadProps['customRequest'] = async (options) => {
    const file = options.file as File
    try {
      await uploadDocument(file)
      options.onSuccess?.({})
      message.success(`${file.name} 已上传，正在解析`)
      await refresh()
    } catch (ex) {
      const error = ex instanceof ApiError ? ex : new Error('上传失败')
      options.onError?.(error)
      message.error(ex instanceof ApiError ? ex.message : '上传失败，请稍后重试')
    }
  }

  const beforeUpload = (file: File) => {
    const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
    if (!ALLOWED.includes(ext)) {
      message.error('暂不支持该文件格式')
      return Upload.LIST_IGNORE
    }
    const max = base?.maxFileBytes ?? 10 * 1024 * 1024
    if (file.size > max) {
      message.error(`单个文件不能超过 ${formatBytes(max)}`)
      return Upload.LIST_IGNORE
    }
    if (base && !base.unlimited && base.usedBytes + file.size > base.maxTotalBytes) {
      message.error(
        `累计上传额度不足（上限 ${formatBytes(base.maxTotalBytes)}，已用 ${formatBytes(base.usedBytes)}）`,
      )
      return Upload.LIST_IGNORE
    }
    return true
  }

  const remove = async (document: KnowledgeDocument) => {
    try {
      await deleteDocument(document.id)
      message.success('已提交删除任务')
      await refresh()
    } catch (ex) {
      message.error(ex instanceof ApiError ? ex.message : '删除失败')
    }
  }

  const retry = async (document: KnowledgeDocument) => {
    try {
      await retryDocument(document.id)
      message.success('已重新提交解析任务')
      await refresh()
    } catch (ex) {
      message.error(ex instanceof ApiError ? ex.message : '重试失败')
    }
  }

  return (
    <div className="knowledge-document-panel">
      <div className="knowledge-base-head">
        <div>
          <div className="knowledge-base-title">{base?.name ?? '我的知识库'}</div>
          <div className="knowledge-base-meta">
            {base ? `${base.documentCount} / ${base.maxDocuments} 个文档` : '加载中'}
            {base ? ` · 单文件上限 ${formatBytes(base.maxFileBytes)}` : ''}
            {base
              ? base.unlimited
                ? ` · 已用 ${formatBytes(base.usedBytes)}（白名单不限量）`
                : ` · 已用 ${formatBytes(base.usedBytes)} / ${formatBytes(base.maxTotalBytes)}`
              : ''}
          </div>
        </div>
        <Tooltip title="刷新">
          <Button
            type="text"
            icon={<ReloadOutlined />}
            loading={loading}
            onClick={() => void refresh()}
          />
        </Tooltip>
      </div>

      <Upload.Dragger
        name="file"
        multiple
        showUploadList={false}
        customRequest={customRequest}
        beforeUpload={beforeUpload}
        className="knowledge-uploader"
      >
        <p className="ant-upload-drag-icon">
          <InboxOutlined />
        </p>
        <p className="ant-upload-text">拖拽文件到这里，或点击选择</p>
        <p className="ant-upload-hint">
          支持 txt / md / pdf / 图片 / docx / xlsx / pptx，Office 暂不支持旧版 doc、xls、ppt
        </p>
      </Upload.Dragger>

      <div className="knowledge-upload-notes">
        <p>面试作品演示，请不要上传涉及隐私、机密、违法的文件。</p>
        <p>视觉模型会消耗大量 token，请不要上传多图片的文档。</p>
        <p>单个文件不超过 10 MB；非白名单用户累计上传上限 100 MB。</p>
      </div>

      <Table<KnowledgeDocument>
        className="knowledge-doc-table"
        rowKey="id"
        size="small"
        loading={loading}
        dataSource={documents}
        pagination={false}
        scroll={{ x: 720 }}
        locale={{ emptyText: '还没有文档，先上传一份资料吧' }}
        columns={[
          {
            title: '文件',
            dataIndex: 'fileName',
            key: 'fileName',
            width: 260,
            render: (_value, record) => (
              <div className="knowledge-doc-name">
                <span title={record.fileName}>{record.fileName}</span>
                {record.errorMessage && (
                  <span className="knowledge-doc-error">{record.errorMessage}</span>
                )}
              </div>
            ),
          },
          {
            title: '状态',
            dataIndex: 'status',
            key: 'status',
            width: 100,
            render: (status: KnowledgeStatus) => {
              const meta = STATUS_META[status] ?? { color: 'default', label: status }
              return <Tag color={meta.color}>{meta.label}</Tag>
            },
          },
          {
            title: '大小',
            dataIndex: 'fileSize',
            key: 'fileSize',
            width: 90,
            render: (value: number) => formatBytes(value),
          },
          {
            title: '内容',
            key: 'content',
            width: 120,
            render: (_value, record) =>
              record.status === 'READY'
                ? `${record.chunkCount} 块 · ${record.imageCount} 图`
                : record.pageCount
                  ? `${record.pageCount} 页`
                  : '—',
          },
          {
            title: '更新时间',
            dataIndex: 'updatedAt',
            key: 'updatedAt',
            width: 150,
            render: (value: string) => dayjs(value).format('MM-DD HH:mm:ss'),
          },
          {
            title: '操作',
            key: 'actions',
            width: 110,
            fixed: 'right',
            render: (_value, record) => (
              <div className="knowledge-actions">
                {record.status === 'FAILED' && record.retryCount < 5 && (
                  <Tooltip title="重试解析">
                    <Button
                      type="text"
                      size="small"
                      icon={<UndoOutlined />}
                      onClick={() => void retry(record)}
                    />
                  </Tooltip>
                )}
                <Popconfirm
                  title="删除这份文档？"
                  description="知识库引用会立即失效，原始文件也会被清理。"
                  okText="删除"
                  cancelText="取消"
                  onConfirm={() => void remove(record)}
                  disabled={record.status === 'DELETING' || record.status === 'DELETED'}
                >
                  <Tooltip title="删除">
                    <Button
                      type="text"
                      danger
                      size="small"
                      icon={<DeleteOutlined />}
                      disabled={record.status === 'DELETING' || record.status === 'DELETED'}
                    />
                  </Tooltip>
                </Popconfirm>
              </div>
            ),
          },
        ]}
      />
    </div>
  )
}
