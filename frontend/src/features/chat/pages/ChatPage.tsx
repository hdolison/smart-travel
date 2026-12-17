import { BookOutlined, MenuOutlined, TeamOutlined } from '@ant-design/icons'
import { Alert, App, Button, Tag, Tooltip, Tour } from 'antd'
import type { TourProps } from 'antd'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError } from '../../../shared/api/http'
import type { ChatMode, ConversationGroup, ConversationSummary, Quota } from '../../../shared/api/types'
import { KnowledgeDrawer } from '../../knowledge/components/KnowledgeDrawer'
import { useAuthStore } from '../../../shared/store/auth'
import { Disclaimer } from '../../../shared/ui/Disclaimer'
import { ThemeToggle } from '../../../shared/ui/ThemeToggle'
import { me, completeOnboarding } from '../../auth/api'
import {
  createConversationGroup,
  deleteConversation,
  deleteConversationGroup,
  listConversationGroups,
  listConversations,
  loadMessages,
  moveConversation,
  renameConversation,
  renameConversationGroup,
  streamChat,
} from '../api'
import { ChatMessage } from '../components/ChatMessage'
import { Composer } from '../components/Composer'
import { ModeBar } from '../components/ModeBar'
import { Sidebar } from '../components/Sidebar'
import { Welcome } from '../components/Welcome'
import { fromDto, type UiMessage } from '../types'
import {
  abortActiveStream,
  clearActiveController,
  mergeLiveMessage,
  setActiveController,
  useLiveStreamStore,
} from '../liveStream'

function normalizeModes(modes: ChatMode[]): ChatMode[] {
  const unique = Array.from(new Set(modes))
  if (unique.includes('KNOWLEDGE')) {
    return unique.filter((mode) => mode !== 'SMART_TRAVEL' && mode !== 'EXPERT_TEAM')
  }
  if (unique.includes('EXPERT_TEAM')) {
    return unique.filter((mode) => mode !== 'SMART_TRAVEL')
  }
  return unique
}

function isTravelMode(mode: ChatMode): boolean {
  return mode === 'SMART_TRAVEL' || mode === 'EXPERT_TEAM'
}

function apiErrorMessage(ex: unknown, fallback: string): string {
  if (ex instanceof ApiError) {
    return ex.problem.errors?.[0]?.message || ex.problem.detail || ex.problem.title || ex.message || fallback
  }
  return fallback
}

function settleRunningAgents(
  message: UiMessage,
  status: 'error' | 'cancelled',
): UiMessage {
  const hasRunning = message.tools.some(
    (trace) =>
      trace.kind === 'agent' &&
      trace.ok === undefined &&
      (trace.status === undefined || trace.status === 'running'),
  )
  if (!hasRunning) {
    return message
  }
  return {
    ...message,
    tools: message.tools.map((trace) =>
      trace.kind === 'agent' &&
      trace.ok === undefined &&
      (trace.status === undefined || trace.status === 'running')
        ? { ...trace, ok: false, status }
        : trace,
    ),
  }
}

export function ChatPage() {
  const navigate = useNavigate()
  const { message: toast } = App.useApp()
  const userId = useAuthStore((state) => state.userId)
  const quota = useAuthStore((state) => state.quota)
  const setQuota = useAuthStore((state) => state.setQuota)
  const logout = useAuthStore((state) => state.logout)

  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [groups, setGroups] = useState<ConversationGroup[]>([])
  const [conversationId, setConversationId] = useState<number | null>(
    () => useLiveStreamStore.getState().live?.conversationId ?? null,
  )
  const [messages, setMessages] = useState<UiMessage[]>([])
  const [modes, setModes] = useState<ChatMode[]>([])
  const [input, setInput] = useState('')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [knowledgeOpen, setKnowledgeOpen] = useState(false)
  const [knowledgeAvailable, setKnowledgeAvailable] = useState(false)
  const [searchFallback, setSearchFallback] = useState<boolean | null>(null)
  const [travelKitAvailable, setTravelKitAvailable] = useState<boolean | null>(null)
  const [tourOpen, setTourOpen] = useState(false)
  const [onboardingSeen, setOnboardingSeen] = useState<boolean | null>(null)

  const live = useLiveStreamStore((state) => state.live)
  const streaming = Boolean(live?.streaming && live.conversationId === conversationId)
  const renderedMessages = mergeLiveMessage(messages, live, conversationId)
  const currentConversationIdRef = useRef<number | null>(conversationId)
  const followingStreamRef = useRef<boolean>(useLiveStreamStore.getState().live !== null)
  const tourShownRef = useRef(false)
  const bottomRef = useRef<HTMLDivElement | null>(null)

  const updateInput = useCallback((value: string) => {
    setInput(value)
  }, [])

  const refreshConversations = useCallback(async () => {
    const [pageResult, groupResult] = await Promise.allSettled([
      listConversations(),
      listConversationGroups(),
    ])
    if (pageResult.status === 'fulfilled') {
      setConversations(pageResult.value.items)
    }
    if (groupResult.status === 'fulfilled') {
      setGroups(groupResult.value)
    }
  }, [])

  const refreshQuota = useCallback(async () => {
    try {
      const result = await me()
      setQuota(result.quota)
      setKnowledgeAvailable(Boolean(result.features?.knowledge))
      setOnboardingSeen(result.onboardingSeen === true)
    } catch {
      // ignore transient failures
    }
  }, [setQuota])

  useEffect(() => {
    void refreshConversations()
    void refreshQuota()
  }, [refreshConversations, refreshQuota])

  useEffect(() => {
    const restoringId = currentConversationIdRef.current
    if (restoringId === null) {
      return
    }
    const liveNow = useLiveStreamStore.getState().live
    if (liveNow) {
      setModes(normalizeModes(liveNow.assistant.modes))
    }
    let active = true
    void loadMessages(restoringId)
      .then((page) => {
        if (active) {
          setMessages(page.items.map(fromDto))
        }
      })
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (onboardingSeen !== false || tourShownRef.current) {
      return
    }
    tourShownRef.current = true
    const timer = window.setTimeout(() => setTourOpen(true), 900)
    return () => window.clearTimeout(timer)
  }, [onboardingSeen])

  const closeTour = () => {
    setTourOpen(false)
    setOnboardingSeen(true)
    void completeOnboarding().catch(() => undefined)
  }

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [renderedMessages])

  const stopStream = useCallback(() => {
    abortActiveStream()
  }, [])

  const reset = useCallback(() => {
    followingStreamRef.current = false
    currentConversationIdRef.current = null
    setConversationId(null)
    setMessages([])
    setModes([])
    updateInput('')
    setSearchFallback(null)
    setTravelKitAvailable(null)
    setSidebarOpen(false)
  }, [updateInput])

  const openConversation = useCallback(
    async (id: number) => {
      followingStreamRef.current = false
      currentConversationIdRef.current = id
      setConversationId(id)
      setSidebarOpen(false)
      setSearchFallback(null)
      setTravelKitAvailable(null)
      try {
        const page = await loadMessages(id)
        setMessages(page.items.map(fromDto))
        const summary = conversations.find((item) => item.id === id)
        setModes(normalizeModes(summary?.modes ?? []))
      } catch (ex) {
        toast.error(ex instanceof ApiError ? ex.message : '加载会话失败')
      }
    },
    [conversations, toast],
  )

  const removeConversation = useCallback(
    async (id: number) => {
      try {
        await deleteConversation(id)
        setConversations((prev) => prev.filter((item) => item.id !== id))
        const liveNow = useLiveStreamStore.getState().live
        if (liveNow?.conversationId === id) {
          abortActiveStream()
          useLiveStreamStore.getState().clear()
        }
        if (conversationId === id) {
          reset()
        }
      } catch (ex) {
        toast.error(ex instanceof ApiError ? ex.message : '删除失败')
      }
    },
    [conversationId, reset, toast],
  )

  const handleRenameConversation = useCallback(
    async (id: number, title: string) => {
      try {
        const updated = await renameConversation(id, title)
        setConversations((prev) =>
          prev.map((item) =>
            item.id === id
              ? { ...item, title: updated.title, groupId: updated.groupId ?? null }
              : item,
          ),
        )
        toast.success('已重命名')
        return true
      } catch (ex) {
        toast.error(apiErrorMessage(ex, '重命名失败'))
        return false
      }
    },
    [toast],
  )

  const handleMoveConversation = useCallback(
    async (id: number, groupId: number | null) => {
      try {
        const updated = await moveConversation(id, groupId)
        const nextGroupId = updated.groupId ?? null
        setConversations((prev) =>
          prev.map((item) => (item.id === id ? { ...item, groupId: nextGroupId } : item)),
        )
        toast.success(nextGroupId === null ? '已移出分组' : '已移动到分组')
      } catch (ex) {
        toast.error(apiErrorMessage(ex, '移动失败'))
      }
    },
    [toast],
  )

  const handleCreateGroup = useCallback(
    async (name: string, moveConversationId?: number) => {
      try {
        const created = await createConversationGroup(name)
        setGroups((prev) => [...prev, created])
        toast.success('已创建分组')
        if (moveConversationId !== undefined) {
          try {
            const moved = await moveConversation(moveConversationId, created.id)
            const nextGroupId = moved.groupId ?? created.id
            setConversations((prev) =>
              prev.map((item) =>
                item.id === moveConversationId ? { ...item, groupId: nextGroupId } : item,
              ),
            )
            toast.success('已移动到分组')
          } catch (ex) {
            toast.error(apiErrorMessage(ex, '移动对话失败'))
          }
        }
        return created
      } catch (ex) {
        toast.error(apiErrorMessage(ex, '创建分组失败'))
        return null
      }
    },
    [toast],
  )

  const handleRenameGroup = useCallback(
    async (id: number, name: string) => {
      try {
        const updated = await renameConversationGroup(id, name)
        setGroups((prev) => prev.map((item) => (item.id === id ? { ...item, name: updated.name } : item)))
        toast.success('已重命名分组')
        return true
      } catch (ex) {
        toast.error(apiErrorMessage(ex, '重命名分组失败'))
        return false
      }
    },
    [toast],
  )

  const handleDeleteGroup = useCallback(
    async (id: number) => {
      try {
        await deleteConversationGroup(id)
        setGroups((prev) => prev.filter((item) => item.id !== id))
        setConversations((prev) =>
          prev.map((item) => (item.groupId === id ? { ...item, groupId: null } : item)),
        )
        toast.success('已删除分组')
      } catch (ex) {
        toast.error(apiErrorMessage(ex, '删除分组失败'))
      }
    },
    [toast],
  )

  const handleSuggestion = (suggestion: {
    prompt: string
    modes: ChatMode[]
  }) => {
    setModes(normalizeModes(suggestion.modes))
    updateInput(suggestion.prompt)
  }

  const send = async () => {
    const text = input.trim()
    if (!text || streaming) {
      return
    }
    const existingLive = useLiveStreamStore.getState().live
    if (existingLive?.streaming) {
      toast.warning('已有会话正在生成中，请等待完成或切回该会话停止')
      return
    }
    const startConversationId = conversationId
    if (existingLive && existingLive.conversationId === startConversationId) {
      setMessages((prev) => mergeLiveMessage(prev, existingLive, startConversationId))
    }
    const activeModes = normalizeModes(modes)
    const assistantId = `live-${Date.now()}`
    const userMessage: UiMessage = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: text,
      thinking: '',
      modes: activeModes,
      tools: [],
      citations: [],
      status: 'done',
    }
    const assistantMessage: UiMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      thinking: '',
      modes: activeModes,
      tools: [],
      citations: [],
      status: 'streaming',
    }

    followingStreamRef.current = true
    useLiveStreamStore.getState().start(assistantId, startConversationId, assistantMessage)
    setMessages((prev) => [...prev, userMessage])
    updateInput('')
    const controller = new AbortController()
    setActiveController(controller)

    const patchLive = (updater: (item: UiMessage) => UiMessage) => {
      useLiveStreamStore.getState().update(assistantId, updater)
    }

    try {
      await streamChat(
        {
          conversationId: startConversationId,
          modes: activeModes,
          message: text,
        },
        controller.signal,
        {
          onMeta: (meta) => {
            useLiveStreamStore.getState().bind(assistantId, meta.conversationId, meta.messageId)
            if (!followingStreamRef.current) {
              return
            }
            const isNew = startConversationId === null
            currentConversationIdRef.current = meta.conversationId
            setConversationId(meta.conversationId)
            setSearchFallback(meta.searchFallback)
            setTravelKitAvailable(meta.travelKitAvailable)
            if (isNew) {
              void refreshConversations()
            }
          },
          onDelta: (channel, chunk) => {
            patchLive((item) => ({
              ...item,
              thinking: channel === 'thinking' ? item.thinking + chunk : item.thinking,
              content: channel === 'answer' ? item.content + chunk : item.content,
            }))
          },
          onToolStart: (trace) => {
            patchLive((item) => ({
              ...item,
              tools: [
                ...item.tools,
                trace.agent ? { ...trace, kind: 'tool' } : trace,
              ],
            }))
          },
          onToolEnd: (trace) => {
            patchLive((item) => {
              const tools = [...item.tools]
              for (let index = tools.length - 1; index >= 0; index -= 1) {
                const candidate = tools[index]
                if (candidate.kind === 'agent' || candidate.ok !== undefined) {
                  continue
                }
                if (candidate.tool !== trace.tool) {
                  continue
                }
                if (trace.agent) {
                  if (candidate.agent !== trace.agent) {
                    continue
                  }
                } else if (candidate.agent) {
                  continue
                }
                tools[index] = { ...candidate, ...trace }
                break
              }
              return { ...item, tools }
            })
          },
          onAgentStart: (trace) => {
            const agent = trace.agent ?? ''
            if (!agent) {
              return
            }
            patchLive((item) => ({
              ...item,
              tools: [
                ...item.tools,
                {
                  ...trace,
                  kind: 'agent',
                  agent,
                  status: trace.status ?? 'running',
                  output: '',
                  thinking: '',
                },
              ],
            }))
          },
          onAgentDelta: (payload) => {
            patchLive((item) => {
              const tools = [...item.tools]
              for (let index = tools.length - 1; index >= 0; index -= 1) {
                const candidate = tools[index]
                if (candidate.kind !== 'agent' || candidate.agent !== payload.agent) {
                  continue
                }
                if (payload.channel === 'thinking') {
                  tools[index] = {
                    ...candidate,
                    thinking: (candidate.thinking ?? '') + payload.text,
                  }
                } else {
                  tools[index] = {
                    ...candidate,
                    output: (candidate.output ?? '') + payload.text,
                  }
                }
                break
              }
              return { ...item, tools }
            })
          },
          onAgentEnd: (trace) => {
            patchLive((item) => {
              const tools = [...item.tools]
              let found = false
              for (let index = tools.length - 1; index >= 0; index -= 1) {
                const candidate = tools[index]
                if (candidate.kind !== 'agent' || candidate.agent !== trace.agent) {
                  continue
                }
                found = true
                tools[index] = {
                  ...candidate,
                  label: trace.label ?? candidate.label,
                  tool: trace.tool ?? candidate.tool,
                  ok: trace.ok ?? candidate.ok,
                  status: trace.status ?? (trace.ok ? 'ok' : 'error'),
                  ms: trace.ms ?? candidate.ms,
                  output:
                    trace.output && trace.output.length > 0
                      ? trace.output
                      : candidate.output ?? '',
                }
                break
              }
              if (!found && trace.agent) {
                tools.push({
                  ...trace,
                  kind: 'agent',
                  status: trace.status ?? (trace.ok ? 'ok' : 'error'),
                  output: trace.output ?? '',
                  thinking: '',
                })
              }
              return { ...item, tools }
            })
          },
          onButlerStatus: (payload) => {
            patchLive((item) => ({ ...item, butler: payload }))
          },
          onCitations: (citations) => {
            patchLive((item) => ({ ...item, citations }))
          },
          onUsage: (usage) => {
            if (usage.quota && userId) {
              const nextQuota: Quota = {
                userId,
                used: usage.quota.used,
                limit: usage.quota.limit,
                remaining: usage.quota.remaining,
                whitelisted: usage.quota.unlimited,
                unlimited: usage.quota.unlimited,
              }
              setQuota(nextQuota)
            }
          },
          onDone: () => {
            patchLive((item) => ({ ...item, status: 'done' }))
          },
          onError: (payload) => {
            patchLive((item) => ({
              ...item,
              status: 'error',
              error: payload.traceId
                ? `${payload.message}（traceId: ${payload.traceId}）`
                : payload.message,
            }))
            toast.error(payload.message)
          },
          onQuotaExceeded: (payload) => {
            toast.error(payload.message || '体验额度已超过限制')
            void refreshQuota()
          },
        },
      )
    } catch (ex) {
      if (ex instanceof DOMException && ex.name === 'AbortError') {
        patchLive((item) => ({
          ...settleRunningAgents(item, 'cancelled'),
          status: 'stopped',
          content: item.content || '已停止生成',
        }))
      } else if (ex instanceof ApiError) {
        const detail = ex.problem.title || ex.problem.detail || ex.message
        patchLive((item) => ({
          ...settleRunningAgents(item, 'error'),
          status: 'error',
          error: detail,
          content: item.content || '',
        }))
        if (ex.status === 429) {
          toast.error(ex.problem.title || '体验额度已超过限制')
          void refreshQuota()
        } else if (ex.status === 409) {
          toast.warning('已有生成中的请求，请等待完成或稍后重试')
        } else {
          toast.error(detail)
        }
      } else {
        patchLive((item) => ({
          ...settleRunningAgents(item, 'error'),
          status: 'error',
          error: '网络异常，请稍后重试',
        }))
        toast.error('网络异常，请稍后重试')
      }
    } finally {
      useLiveStreamStore.getState().finish(assistantId)
      clearActiveController(controller)
      void refreshConversations()
      void refreshQuota()
    }
  }

  const handleLogout = () => {
    abortActiveStream()
    useLiveStreamStore.getState().clear()
    logout()
    navigate('/login', { replace: true })
  }

  const bySelector = (selector: string) => () =>
    document.querySelector<HTMLElement>(selector) ?? document.body

  const tourSteps: TourProps['steps'] = [
    {
      title: '欢迎体验',
      description: '这是面试演示作品。核心能力有两块：智能出行行程规划、个人知识库问答，下面按顺序了解。',
      target: bySelector('.chat-scroll'),
    },
    {
      title: '智能出行 · 行程规划',
      description:
        '选择“智能出行”或“多助手协作”，直接用自然语言描述出发地、目的地、日期、人数和偏好，Agent 会自动规划逐日行程、交通与预算；信息不足时先追问澄清，想更细致可叠加深度思考、智能搜索。',
      target: bySelector('.mode-bar'),
    },
    {
      title: '输入与发送',
      description: '输入需求后按 Enter 发送，Shift + Enter 换行，生成过程中可以随时停止。',
      target: bySelector('.composer'),
    },
    {
      title: '联系作者',
      description: '招聘合作或想了解实现细节，可以在这里联系作者。',
      target: bySelector('.author-topbar-button'),
    },
  ]
  if (knowledgeAvailable) {
    tourSteps.splice(2, 0, {
      title: '知识库 · 文档问答',
      description:
        '上传 PDF/Word/Markdown 后就拥有了自己的知识库：混合检索 + 重排给出带页码、图片引用的回答；上传记录里可以看到每份文档从解析到向量化完成的完整链路。',
      target: bySelector('.knowledge-topbar-button'),
    })
  }

  return (
    <div className="chat-shell">
      <Sidebar
        conversations={conversations}
        groups={groups}
        currentId={conversationId}
        userId={userId}
        quota={quota}
        open={sidebarOpen}
        onSelect={(id) => void openConversation(id)}
        onNew={reset}
        onDelete={(id) => void removeConversation(id)}
        onRenameConversation={handleRenameConversation}
        onMoveConversation={handleMoveConversation}
        onCreateGroup={handleCreateGroup}
        onRenameGroup={handleRenameGroup}
        onDeleteGroup={handleDeleteGroup}
        onLogout={handleLogout}
        onClose={() => setSidebarOpen(false)}
      />

      <div className="chat-main">
        <header className="chat-topbar">
          <div className="chat-topbar-left">
            <Button
              type="text"
              className="sidebar-toggle"
              icon={<MenuOutlined />}
              onClick={() => setSidebarOpen(true)}
              aria-label="打开会话列表"
            />
            <span className="chat-title">
              {conversationId ? conversations.find((item) => item.id === conversationId)?.title ?? '对话' : '新对话'}
            </span>
            <Tag color="blue">面试演示</Tag>
          </div>
          <div className="chat-topbar-right">
            {knowledgeAvailable && (
              <Tooltip title="上传文档，按知识库问答">
                <Button
                  type="text"
                  icon={<BookOutlined />}
                  className="knowledge-topbar-button"
                  onClick={() => setKnowledgeOpen(true)}
                >
                  <span className="knowledge-button-text">我的知识库</span>
                </Button>
              </Tooltip>
            )}
            <Tooltip title="联系作者 / 招聘合作">
              <Button
                type="text"
                icon={<TeamOutlined />}
                className="author-topbar-button"
                onClick={() => navigate('/author')}
              >
                联系/招聘作者
              </Button>
            </Tooltip>
            <ThemeToggle />
          </div>
        </header>

        <div className="chat-scroll">
          {renderedMessages.length === 0 ? (
            <Welcome onPick={handleSuggestion} />
          ) : (
            <div className="message-list">
              {renderedMessages.map((item) => (
                <ChatMessage key={item.id} message={item} />
              ))}
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        <div className="chat-composer-area">
          <div className="composer-inner">
            <ModeBar
              value={modes}
              onChange={setModes}
              knowledgeAvailable={knowledgeAvailable}
            />
            {modes.includes('SMART_SEARCH') && searchFallback && (
              <Alert
                type="info"
                showIcon
                className="composer-alert"
                message="未配置联网搜索 Key，当前使用高德地点检索降级"
              />
            )}
            {modes.some(isTravelMode) && travelKitAvailable === false && (
              <Alert
                type="warning"
                showIcon
                className="composer-alert"
                message="本地旅行数据暂不可用，景点数据可能降级为联网搜索"
              />
            )}
            <Composer
              value={input}
              onChange={updateInput}
              onSend={() => void send()}
              onStop={stopStream}
              streaming={streaming}
            />
            <Disclaimer />
          </div>
        </div>
      </div>

      <KnowledgeDrawer open={knowledgeOpen} onClose={() => setKnowledgeOpen(false)} />
      <Tour open={tourOpen} steps={tourSteps} onClose={closeTour} onFinish={closeTour} />
    </div>
  )
}
