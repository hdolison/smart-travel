import { BookOutlined, BulbOutlined, EnvironmentOutlined, GlobalOutlined, TeamOutlined } from '@ant-design/icons'
import { Tooltip } from 'antd'
import type { ReactNode } from 'react'
import type { ChatMode } from '../../../shared/api/types'

const MODES: Array<{
  key: ChatMode
  label: string
  icon: ReactNode
  tip: string
}> = [
  {
    key: 'DEEP_THINKING',
    label: '深度思考',
    icon: <BulbOutlined />,
    tip: '开启模型思考；与智能搜索同选即“深度思考搜索”',
  },
  {
    key: 'SMART_SEARCH',
    label: '智能搜索',
    icon: <GlobalOutlined />,
    tip: '服务端联网搜索与网页阅读；未配置搜索 Key 时降级高德地点检索',
  },
  {
    key: 'SMART_TRAVEL',
    label: '智能出行',
    icon: <EnvironmentOutlined />,
    tip: '智能出行可规划行程，并查询天气、路线、火车票、酒店与景点门票',
  },
  {
    key: 'EXPERT_TEAM',
    label: '多助手协作',
    icon: <TeamOutlined />,
    tip: '出行管家校验出行时间并按依赖并发调度多个助手，实时展示助手过程（行程/车票/天气/酒店/门票/搜索），与智能出行、知识库互斥',
  },
  {
    key: 'KNOWLEDGE',
    label: '知识库问答',
    icon: <BookOutlined />,
    tip: '只依据你上传的文档回答，并显示引用片段与原文图片；与智能出行、多助手协作互斥',
  },
]

const TRAVEL_CLASS_MODES: ChatMode[] = ['SMART_TRAVEL', 'EXPERT_TEAM', 'KNOWLEDGE']

interface Props {
  value: ChatMode[]
  onChange: (modes: ChatMode[]) => void
  knowledgeAvailable?: boolean
}

export function ModeBar({ value, onChange, knowledgeAvailable = false }: Props) {
  const toggle = (mode: ChatMode) => {
    if (value.includes(mode)) {
      onChange(value.filter((item) => item !== mode))
      return
    }
    let next = value.filter((item) =>
      TRAVEL_CLASS_MODES.includes(mode)
        ? !TRAVEL_CLASS_MODES.includes(item) || item === mode
        : true,
    )
    next = [...next, mode]
    onChange(next)
  }

  const modes = MODES.filter(
    (mode) => mode.key !== 'KNOWLEDGE' || knowledgeAvailable,
  )

  return (
    <div className="mode-bar">
      {modes.map((mode) => (
        <Tooltip key={mode.key} title={mode.tip}>
          <button
            type="button"
            className={`mode-pill${value.includes(mode.key) ? ' active' : ''}`}
            onClick={() => toggle(mode.key)}
            aria-pressed={value.includes(mode.key)}
          >
            {mode.icon}
            <span>{mode.label}</span>
          </button>
        </Tooltip>
      ))}
      {value.length === 0 && <span className="mode-hint">纯聊天模式，不会调用工具</span>}
    </div>
  )
}
