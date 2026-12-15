import { RobotOutlined, UserOutlined } from '@ant-design/icons'
import { Alert, Tag } from 'antd'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { CitationList } from '../../knowledge/components/CitationList'
import type { UiMessage } from '../types'
import { ThinkingPanel } from './ThinkingPanel'
import { ExpertTeamTrace } from './ExpertTeamTrace'
import { ToolTrace } from './ToolTrace'

const MODE_LABELS: Record<string, string> = {
  DEEP_THINKING: '深度思考',
  SMART_SEARCH: '智能搜索',
  SMART_TRAVEL: '智能出行',
  EXPERT_TEAM: '多助手协作',
  KNOWLEDGE: '知识库问答',
}

interface Props {
  message: UiMessage
}

export function ChatMessage({ message }: Props) {
  const isUser = message.role === 'user'
  const streaming = message.status === 'streaming'
  const hasAgentTrace = message.tools.some((trace) => trace.kind === 'agent')
  const showTeamTrace =
    message.modes.includes('EXPERT_TEAM') && (hasAgentTrace || Boolean(message.butler))

  return (
    <article className={`chat-message ${isUser ? 'from-user' : 'from-assistant'}`}>
      <div className="message-avatar">{isUser ? <UserOutlined /> : <RobotOutlined />}</div>
      <div className="message-body">
        <div className="message-meta">
          <span>{isUser ? '你' : '智能出行助手'}</span>
          {!isUser &&
            message.modes.map((mode) => (
              <Tag key={mode} color="blue" className="mode-tag">
                {MODE_LABELS[mode] ?? mode}
              </Tag>
            ))}
        </div>

        {!isUser && (
          <ThinkingPanel thinking={message.thinking} streaming={streaming} />
        )}
        {!isUser && showTeamTrace && (
          <ExpertTeamTrace
            tools={message.tools}
            streaming={streaming}
            butler={message.butler}
            status={message.status}
          />
        )}
        {!isUser && !showTeamTrace && <ToolTrace tools={message.tools} streaming={streaming} />}

        {isUser ? (
          <div className="user-bubble">{message.content}</div>
        ) : (
          <div className="markdown-body">
            <ReactMarkdown
              remarkPlugins={[[remarkGfm, { singleTilde: false }]]}
              components={{
                a: ({ node: _node, ...props }) => (
                  <a {...props} target="_blank" rel="noopener noreferrer" />
                ),
              }}
            >
              {message.content || (streaming ? ' ' : '')}
            </ReactMarkdown>
            {streaming && <span className="stream-cursor" />}
          </div>
        )}

        {!isUser && message.citations.length > 0 && (
          <CitationList citations={message.citations} />
        )}

        {message.status === 'stopped' && (
          <div className="message-note">已停止生成</div>
        )}
        {message.error && (
          <Alert type="error" showIcon message={message.error} className="message-error" />
        )}
      </div>
    </article>
  )
}
