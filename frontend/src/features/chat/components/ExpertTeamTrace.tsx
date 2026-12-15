import {
  ApartmentOutlined,
  CheckCircleOutlined,
  InfoCircleOutlined,
  LoadingOutlined,
  WarningOutlined,
} from '@ant-design/icons'
import { useEffect, useRef, useState } from 'react'
import type { ButlerStatusPayload, ToolTrace } from '../../../shared/api/types'
import type { UiMessage } from '../types'

interface Props {
  tools: ToolTrace[]
  streaming: boolean
  butler?: ButlerStatusPayload | null
  status: UiMessage['status']
}

type TraceState = 'running' | 'ok' | 'failed'

const AVATAR_CLASSES: Record<string, string> = {
  itinerary: 'agent-avatar-blue',
  transport: 'agent-avatar-violet',
  map: 'agent-avatar-teal',
  hotel: 'agent-avatar-amber',
  ticket: 'agent-avatar-rose',
  search: 'agent-avatar-indigo',
}

function avatarClass(agentId?: string): string {
  return (agentId && AVATAR_CLASSES[agentId]) || 'agent-avatar-default'
}

function isAgentTrace(trace: ToolTrace): boolean {
  return trace.kind === 'agent' && Boolean(trace.agent)
}

function traceState(trace: ToolTrace, streaming: boolean): TraceState {
  if (trace.status === 'timeout' || trace.status === 'cancelled'
    || trace.status === 'error' || trace.ok === false) {
    return 'failed'
  }
  if (trace.ok === true || trace.status === 'ok') {
    return 'ok'
  }
  return streaming ? 'running' : 'failed'
}

function formatMs(ms?: number): string {
  if (ms === undefined || ms === null) {
    return ''
  }
  if (ms >= 1000) {
    return `${(ms / 1000).toFixed(1)}s`
  }
  return `${ms}ms`
}

function statusText(trace: ToolTrace, streaming: boolean): string {
  if (trace.status === 'timeout') {
    return '查询超时'
  }
  if (trace.status === 'cancelled') {
    return '已取消'
  }
  if (trace.status === 'error' || trace.ok === false) {
    return '查询失败'
  }
  if (trace.ok === true || trace.status === 'ok') {
    const ms = formatMs(trace.ms)
    return ms ? `已完成 · ${ms}` : '已完成'
  }
  return streaming ? '查询中…' : '未完成'
}

function StateIcon({ state }: { state: TraceState }) {
  if (state === 'running') {
    return <LoadingOutlined spin />
  }
  if (state === 'ok') {
    return <CheckCircleOutlined />
  }
  return <WarningOutlined />
}

function AgentChannelPanel({
  agent,
  tools,
  streaming,
}: {
  agent: ToolTrace
  tools: ToolTrace[]
  streaming: boolean
}) {
  const streamRef = useRef<HTMLDivElement | null>(null)
  const output = agent.output ?? ''
  const thinking = agent.thinking ?? ''
  const state = traceState(agent, streaming)
  const running = state === 'running'
  const label = agent.label ?? agent.agent ?? '助手'

  useEffect(() => {
    if (streamRef.current) {
      streamRef.current.scrollTop = streamRef.current.scrollHeight
    }
  }, [output, thinking])

  return (
    <div className="agent-channel-panel">
      <div className="agent-panel-head">
        <div className="agent-panel-title">
          <strong>{label}</strong>
          <span className="agent-panel-id">{agent.agent}</span>
        </div>
        <span className={`agent-status ${state}`}>
          <StateIcon state={state} />
          {statusText(agent, streaming)}
        </span>
      </div>

      {agent.task && (
        <div className="agent-task">
          <span className="agent-task-label">派活任务</span>
          <span>{agent.task}</span>
        </div>
      )}

      <div className="agent-section">
        <div className="agent-section-title">工具调用 · {tools.length}</div>
        {tools.length > 0 ? (
          <ul className="agent-tool-list">
            {tools.map((tool, index) => (
              <li key={`${tool.tool}-${index}`}>
                <span className="tool-name">{tool.tool}</span>
                {tool.ok === undefined ? (
                  <span className="tool-pending">
                    <LoadingOutlined spin /> 调用中
                  </span>
                ) : tool.ok ? (
                  <span className="tool-ok">
                    <CheckCircleOutlined /> {formatMs(tool.ms) || '0ms'}
                  </span>
                ) : (
                  <span className="tool-fail">
                    <WarningOutlined /> 失败
                  </span>
                )}
                {tool.args && <code className="tool-args">{tool.args}</code>}
              </li>
            ))}
          </ul>
        ) : (
          <div className="agent-empty">
            {running ? '正在准备工具调用…' : '该助手未调用外部工具'}
          </div>
        )}
      </div>

      <div className="agent-section">
        <div className="agent-section-title">
          助手实时输出
          {running && (
            <span className="agent-live">
              <LoadingOutlined spin /> SSE 流
            </span>
          )}
        </div>
        <div className="agent-stream" ref={streamRef}>
          {thinking && (
            <div className="agent-thinking">
              <span className="agent-stream-label">思考</span>
              {thinking}
            </div>
          )}
          {output ? (
            <div className="agent-output">{output}</div>
          ) : running ? (
            <div className="agent-waiting">
              <LoadingOutlined spin /> 等待 {label} 输出…
            </div>
          ) : (
            <div className="agent-empty">该助手未返回文本结论</div>
          )}
          {running && output && <span className="stream-cursor" />}
        </div>
      </div>
    </div>
  )
}

export function ExpertTeamTrace({ tools, streaming, butler, status }: Props) {
  const [displayedAgent, setDisplayedAgent] = useState<string | null>(null)
  const agents = tools.filter(isAgentTrace)
  const nestedByAgent = new Map<string, ToolTrace[]>()
  for (const trace of tools) {
    if (isAgentTrace(trace) || !trace.agent) {
      continue
    }
    const list = nestedByAgent.get(trace.agent) ?? []
    list.push(trace)
    nestedByAgent.set(trace.agent, list)
  }

  useEffect(() => {
    if (!streaming) {
      setDisplayedAgent(null)
    }
  }, [streaming])

  const runningIds = agents
    .filter((agent) => traceState(agent, streaming) === 'running')
    .map((agent) => agent.agent as string)
  const activeId = displayedAgent && runningIds.includes(displayedAgent)
    ? displayedAgent
    : runningIds[0] ?? null
  const activeAgent = activeId
    ? agents.find((agent) => agent.agent === activeId)
    : undefined

  const butlerText = butler?.text ?? ''
  const rejecting = butler?.phase === 'rejected'
  const clarifying = butler?.phase === 'clarifying'
  let statusLine = butlerText
  let statusKind: 'running' | 'ok' | 'warning' | 'info' = 'info'
  if (streaming) {
    statusLine = butlerText || (agents.length === 0
      ? '管家正在分析需求，安排合适的助手…'
      : '管家正在调度助手…')
    statusKind = 'running'
  } else if (rejecting) {
    statusLine = butlerText || '当前出行时间安排不合理，无法安排行程。'
    statusKind = 'warning'
  } else if (clarifying) {
    statusLine = '管家正在确认出行条件'
    statusKind = 'info'
  } else if (status === 'stopped' || status === 'error') {
    statusLine = '管家调度已中断'
    statusKind = 'warning'
  } else if (agents.length > 0) {
    statusLine = butlerText && butler?.phase !== 'synthesizing'
      ? butlerText
      : '管家已完成汇总'
    statusKind = 'ok'
  } else if (butlerText) {
    statusKind = 'ok'
  }

  return (
    <section className="team-trace">
      <div className="team-trace-head">
        <span className="team-trace-title">
          <ApartmentOutlined /> 子智能体
        </span>
        <span className={`team-trace-badge${streaming ? ' running' : ''}`}>
          {streaming ? '调度进行中' : '调度已结束'}
        </span>
      </div>

      {agents.length > 0 && (
        <ul className="agent-list" role="listbox" aria-label="子智能体">
          {agents.map((agent, index) => {
            const state = traceState(agent, streaming)
            const label = agent.label ?? agent.agent ?? '助手'
            const active = state === 'running' && agent.agent === activeId
            const clickable = state === 'running'
            const task = (agent.task ?? '').trim()
            return (
              <li key={`${agent.agent}-${index}`}>
                <button
                  type="button"
                  role="option"
                  aria-selected={active}
                  disabled={!clickable}
                  className={`agent-row ${state}${active ? ' selected' : ''}`}
                  title={statusText(agent, streaming)}
                  onClick={() => {
                    if (clickable && agent.agent) {
                      setDisplayedAgent(agent.agent)
                    }
                  }}
                >
                  <span
                    className={`agent-avatar ${avatarClass(agent.agent)}`}
                    aria-hidden="true"
                  />
                  <span className="agent-row-text">
                    <span className="agent-row-label">{label}</span>
                    {task && <span className="agent-row-task"> · {task}</span>}
                  </span>
                  <span className={`agent-row-state ${state}`}>
                    <StateIcon state={state} />
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}

      {statusLine && (
        <div className={`butler-status ${statusKind}`}>
          {statusKind === 'running' ? (
            <LoadingOutlined spin />
          ) : statusKind === 'warning' ? (
            <WarningOutlined />
          ) : statusKind === 'info' ? (
            <InfoCircleOutlined />
          ) : (
            <CheckCircleOutlined />
          )}
          <span>{statusLine}</span>
        </div>
      )}

      {activeAgent && (
        <div className="agent-channels-wrap">
          <AgentChannelPanel
            key={activeAgent.agent}
            agent={activeAgent}
            tools={nestedByAgent.get(activeAgent.agent ?? '') ?? []}
            streaming={streaming}
          />
        </div>
      )}
    </section>
  )
}
