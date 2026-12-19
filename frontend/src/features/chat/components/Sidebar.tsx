import {
  CheckOutlined,
  CodeOutlined,
  DeleteOutlined,
  EditOutlined,
  FolderAddOutlined,
  FolderOpenOutlined,
  FolderOutlined,
  FormOutlined,
  PlusOutlined,
  ReadOutlined,
  RightOutlined,
  RobotOutlined,
  UserOutlined,
} from '@ant-design/icons'
import { Button, Dropdown, Input, Modal, Popconfirm, Tag, Tooltip } from 'antd'
import type { InputRef, MenuProps } from 'antd'
import dayjs from 'dayjs'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import type { ConversationGroup, ConversationSummary, Quota } from '../../../shared/api/types'
import { QuotaBar } from '../../../shared/ui/QuotaBar'

interface Props {
  conversations: ConversationSummary[]
  groups: ConversationGroup[]
  currentId: number | null
  userId: string | null
  quota: Quota | null
  open: boolean
  onSelect: (id: number) => void
  onNew: () => void
  onDelete: (id: number) => void
  onRenameConversation: (id: number, title: string) => Promise<boolean>
  onMoveConversation: (id: number, groupId: number | null) => Promise<void>
  onCreateGroup: (name: string, moveConversationId?: number) => Promise<ConversationGroup | null>
  onRenameGroup: (id: number, name: string) => Promise<boolean>
  onDeleteGroup: (id: number) => Promise<void>
  onLogout: () => void
  onClose: () => void
}

type EditorState =
  | { kind: 'createGroup'; moveConversationId?: number }
  | { kind: 'renameGroup'; groupId: number }
  | { kind: 'renameConversation'; conversationId: number }

const MAX_GROUP_NAME = 30
const MAX_CONVERSATION_TITLE = 60

function groupLabel(updatedAt: string) {
  const updated = dayjs(updatedAt)
  const today = dayjs().startOf('day')
  if (updated.isAfter(today)) {
    return '今天'
  }
  if (updated.isAfter(today.subtract(1, 'day'))) {
    return '昨天'
  }
  return '更早'
}

export function Sidebar({
  conversations,
  groups,
  currentId,
  userId,
  quota,
  open,
  onSelect,
  onNew,
  onDelete,
  onRenameConversation,
  onMoveConversation,
  onCreateGroup,
  onRenameGroup,
  onDeleteGroup,
  onLogout,
  onClose,
}: Props) {
  const [editor, setEditor] = useState<EditorState | null>(null)
  const [editorValue, setEditorValue] = useState('')
  const [saving, setSaving] = useState(false)
  const [expandedGroupId, setExpandedGroupId] = useState<number | null>(null)
  const groupInitializedRef = useRef(false)
  const editorInputRef = useRef<InputRef>(null)

  useEffect(() => {
    if (groupInitializedRef.current || groups.length === 0) {
      return
    }
    groupInitializedRef.current = true
    const activeGroupId = conversations.find((item) => item.id === currentId)?.groupId
    const initial = groups.find((group) => group.id === activeGroupId)?.id ?? groups[0].id
    setExpandedGroupId(initial)
  }, [groups, conversations, currentId])

  useEffect(() => {
    if (expandedGroupId !== null && !groups.some((group) => group.id === expandedGroupId)) {
      setExpandedGroupId(null)
    }
  }, [groups, expandedGroupId])

  useEffect(() => {
    if (!editor) {
      return
    }
    const timer = window.setTimeout(() => {
      editorInputRef.current?.focus()
      editorInputRef.current?.select()
    }, 60)
    return () => window.clearTimeout(timer)
  }, [editor])

  const itemsByGroup = new Map<number, ConversationSummary[]>()
  groups.forEach((group) => itemsByGroup.set(group.id, []))
  const ungrouped: ConversationSummary[] = []
  conversations.forEach((item) => {
    if (item.groupId != null && itemsByGroup.has(item.groupId)) {
      itemsByGroup.get(item.groupId)!.push(item)
    } else {
      ungrouped.push(item)
    }
  })
  const grouped = ungrouped.reduce<Record<string, ConversationSummary[]>>((acc, item) => {
    const label = groupLabel(item.updatedAt)
    acc[label] = acc[label] ?? []
    acc[label].push(item)
    return acc
  }, {})

  const openCreateGroup = (moveConversationId?: number) => {
    setEditor({ kind: 'createGroup', moveConversationId })
    setEditorValue('')
  }

  const openRenameGroup = (group: ConversationGroup) => {
    setEditor({ kind: 'renameGroup', groupId: group.id })
    setEditorValue(group.name)
  }

  const openRenameConversation = (item: ConversationSummary) => {
    setEditor({ kind: 'renameConversation', conversationId: item.id })
    setEditorValue(item.title || '')
  }

  const editorTitle = !editor
    ? ''
    : editor.kind === 'createGroup'
      ? editor.moveConversationId !== undefined
        ? '新建分组并移入'
        : '新建分组'
      : editor.kind === 'renameGroup'
        ? '重命名分组'
        : '重命名对话'

  const editorMaxLength = editor?.kind === 'renameConversation' ? MAX_CONVERSATION_TITLE : MAX_GROUP_NAME
  const trimmedValue = editorValue.trim()
  const submitDisabled = trimmedValue.length === 0 || trimmedValue.length > editorMaxLength

  const submitEditor = async () => {
    if (!editor || submitDisabled || saving) {
      return
    }
    setSaving(true)
    let success = false
    try {
      if (editor.kind === 'createGroup') {
        const created = await onCreateGroup(trimmedValue, editor.moveConversationId)
        if (created) {
          setExpandedGroupId(created.id)
          success = true
        }
      } else if (editor.kind === 'renameGroup') {
        success = await onRenameGroup(editor.groupId, trimmedValue)
      } else {
        success = await onRenameConversation(editor.conversationId, trimmedValue)
      }
    } finally {
      setSaving(false)
    }
    if (success) {
      setEditor(null)
    }
  }

  const handleMoveMenuClick = (item: ConversationSummary, key: string) => {
    if (key === 'new-group') {
      openCreateGroup(item.id)
      return
    }
    if (key === 'ungroup') {
      if (item.groupId != null) {
        void onMoveConversation(item.id, null)
      }
      return
    }
    if (key.startsWith('group:')) {
      const targetId = Number(key.slice('group:'.length))
      if (!Number.isNaN(targetId) && targetId !== item.groupId) {
        setExpandedGroupId(targetId)
        void onMoveConversation(item.id, targetId)
      }
    }
  }

  const moveMenuItems = (item: ConversationSummary): MenuProps['items'] => [
    {
      key: 'ungroup',
      label: '移出分组',
      icon: <FolderOutlined />,
      disabled: item.groupId == null,
    },
    ...(groups.length > 0 ? [{ type: 'divider' as const }] : []),
    ...groups.map((group) => ({
      key: `group:${group.id}`,
      label: group.name,
      icon: item.groupId === group.id ? <CheckOutlined /> : undefined,
    })),
    ...(groups.length > 0 ? [{ type: 'divider' as const }] : []),
    { key: 'new-group', label: '新建分组…', icon: <FolderAddOutlined /> },
  ]

  const renderConversation = (item: ConversationSummary) => (
    <div
      key={item.id}
      className={`conversation-item${currentId === item.id ? ' active' : ''}`}
      onClick={() => onSelect(item.id)}
      role="button"
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.key === 'Enter') {
          onSelect(item.id)
        }
      }}
    >
      <span className="conversation-title" title={item.title || '未命名对话'}>
        {item.title || '未命名对话'}
      </span>
      <div
        className="conversation-actions"
        onClick={(event) => event.stopPropagation()}
        onKeyDown={(event) => event.stopPropagation()}
      >
        <Button
          type="text"
          size="small"
          className="conversation-action"
          icon={<FormOutlined />}
          title="重命名"
          aria-label="重命名对话"
          onClick={() => openRenameConversation(item)}
        />
        <Dropdown
          trigger={['click']}
          placement="bottomRight"
          menu={{
            items: moveMenuItems(item),
            onClick: ({ key }) => handleMoveMenuClick(item, key),
          }}
        >
          <Button
            type="text"
            size="small"
            className="conversation-action"
            icon={<FolderOutlined />}
            title="移动到分组"
            aria-label="移动到分组"
          />
        </Dropdown>
        <Popconfirm
          title="删除这个会话？"
          okText="删除"
          cancelText="取消"
          onConfirm={() => onDelete(item.id)}
        >
          <Button
            type="text"
            size="small"
            className="conversation-action"
            icon={<DeleteOutlined />}
            title="删除会话"
            aria-label="删除会话"
          />
        </Popconfirm>
      </div>
    </div>
  )

  return (
    <>
      {open && <div className="sidebar-backdrop" onClick={onClose} />}
      <aside className={`sidebar${open ? ' open' : ''}`}>
        <div className="sidebar-head">
          <Link to="/" className="brand brand-small">
            <img src="/logo.jpg" alt="" className="brand-logo" />
            <span>智能出行</span>
          </Link>
          <Tag color="blue">Demo</Tag>
        </div>

        <div className="sidebar-actions">
          <Button type="primary" icon={<PlusOutlined />} onClick={onNew} className="new-chat">
            新建对话
          </Button>
          <Tooltip title="新建分组">
            <Button
              icon={<FolderAddOutlined />}
              onClick={() => openCreateGroup()}
              className="new-group"
              aria-label="新建分组"
            />
          </Tooltip>
        </div>

        <div className="conversation-list">
          {groups.map((group) => {
            const items = itemsByGroup.get(group.id) ?? []
            return (
              <div key={`group-${group.id}`} className="conversation-group custom-group">
                <div className="conversation-group-head">
                  <button
                    type="button"
                    className="group-toggle"
                    onClick={() =>
                      setExpandedGroupId((current) => (current === group.id ? null : group.id))
                    }
                    aria-expanded={expandedGroupId === group.id}
                    title={group.name}
                  >
                    <RightOutlined
                      className={`group-chevron${expandedGroupId === group.id ? ' open' : ''}`}
                    />
                    <FolderOpenOutlined />
                    <span className="group-name-text">{group.name}</span>
                  </button>
                  <div className="group-actions" onClick={(event) => event.stopPropagation()}>
                    <Button
                      type="text"
                      size="small"
                      className="conversation-action"
                      icon={<EditOutlined />}
                      title="重命名分组"
                      aria-label="重命名分组"
                      onClick={() => openRenameGroup(group)}
                    />
                    <Popconfirm
                      title="删除这个分组？"
                      description="分组内的对话会移回未分组"
                      okText="删除"
                      cancelText="取消"
                      onConfirm={() => onDeleteGroup(group.id)}
                    >
                      <Button
                        type="text"
                        size="small"
                        className="conversation-action"
                        icon={<DeleteOutlined />}
                        title="删除分组"
                        aria-label="删除分组"
                      />
                    </Popconfirm>
                  </div>
                </div>
                {expandedGroupId === group.id &&
                  (items.length > 0 ? (
                    items.map(renderConversation)
                  ) : (
                    <div className="conversation-group-empty">暂无对话</div>
                  ))}
              </div>
            )
          })}

          {Object.entries(grouped).map(([label, items]) => (
            <div key={label} className="conversation-group">
              <div className="conversation-group-label">{label}</div>
              {items.map(renderConversation)}
            </div>
          ))}
          {conversations.length === 0 && groups.length === 0 && (
            <div className="conversation-empty">还没有对话</div>
          )}
        </div>

        <div className="sidebar-foot">
          {quota?.unlimited && (
            <>
              <a
                className="sidebar-doc-link"
                href="/docs/lessons-spring/index.html"
                target="_blank"
                rel="noreferrer"
              >
                <ReadOutlined />
                <span>Spring Cloud 小世界索引</span>
              </a>
              <a
                className="sidebar-doc-link"
                href="/docs/lessons-python/index.html"
                target="_blank"
                rel="noreferrer"
              >
                <CodeOutlined />
                <span>Python AI 小世界索引</span>
              </a>
              <a
                className="sidebar-doc-link"
                href="/docs/lessons-spring-ai-alibaba/index.html"
                target="_blank"
                rel="noreferrer"
              >
                <RobotOutlined />
                <span>Spring AI Alibaba 小世界索引</span>
              </a>
            </>
          )}
          <QuotaBar quota={quota} compact />
          <div className="sidebar-user">
            <UserOutlined />
            <span>{userId}</span>
          </div>
          <div className="sidebar-links">
            <Link to="/author">联系/招聘作者</Link>
            <button type="button" className="link-button" onClick={onLogout}>
              退出登录
            </button>
          </div>
        </div>
      </aside>

      <Modal
        open={editor !== null}
        title={editorTitle}
        okText="保存"
        cancelText="取消"
        onOk={() => void submitEditor()}
        onCancel={() => {
          if (!saving) {
            setEditor(null)
          }
        }}
        okButtonProps={{ disabled: submitDisabled, loading: saving }}
        cancelButtonProps={{ disabled: saving }}
        maskClosable={!saving}
        keyboard={!saving}
        width={380}
        centered
      >
        <Input
          ref={editorInputRef}
          value={editorValue}
          onChange={(event) => setEditorValue(event.target.value)}
          maxLength={editorMaxLength}
          showCount
          disabled={saving}
          placeholder={editor?.kind === 'renameConversation' ? '输入对话名称' : '输入分组名称'}
          onPressEnter={() => void submitEditor()}
        />
      </Modal>
    </>
  )
}
