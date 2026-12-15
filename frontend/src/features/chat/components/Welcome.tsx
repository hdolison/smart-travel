import { CompassOutlined, EnvironmentOutlined, GlobalOutlined, TeamOutlined, ThunderboltOutlined } from '@ant-design/icons'
import type { ReactNode } from 'react'
import type { ChatMode, TripPlan } from '../../../shared/api/types'

interface Suggestion {
  title: string
  prompt: string
  modes: ChatMode[]
  plan?: TripPlan
  icon: ReactNode
}

const SUGGESTIONS: Suggestion[] = [
  {
    title: '杭州三天亲子游',
    prompt: '帮我规划杭州三天亲子行程，节奏轻松，想看自然风光和博物馆',
    modes: ['SMART_TRAVEL', 'SMART_SEARCH'],
    plan: { city: '杭州', travelers: 2, budget: 'moderate', pace: 'relaxed', interests: ['亲子', '自然风光'] },
    icon: <EnvironmentOutlined />,
  },
  {
    title: '北京周末路线',
    prompt: '北京周末两天怎么安排？想去经典景点，顺便查一下天气和交通',
    modes: ['SMART_TRAVEL'],
    plan: { city: '北京', travelers: 1, budget: 'moderate', pace: 'balanced' },
    icon: <CompassOutlined />,
  },
  {
    title: '西湖附近美食',
    prompt: '西湖附近有什么本地美食？给出具体地点和理由',
    modes: ['SMART_SEARCH'],
    icon: <GlobalOutlined />,
  },
  {
    title: '长沙三日游 · 多助手',
    prompt: '高铁从广州出发去长沙玩三天，帮我规划行程并查往返高铁、酒店和门票，预算 3000 元',
    modes: ['EXPERT_TEAM'],
    plan: {
      departureCity: '广州',
      city: '长沙',
      travelers: 2,
      budget: 'moderate',
      pace: 'balanced',
      interests: ['亲子'],
    },
    icon: <TeamOutlined />,
  },
  {
    title: '比较西湖与千岛湖',
    prompt: '比较西湖和千岛湖哪个更适合 12 月周末游，给出依据和来源',
    modes: ['DEEP_THINKING', 'SMART_SEARCH'],
    icon: <ThunderboltOutlined />,
  },
]

interface Props {
  onPick: (suggestion: { prompt: string; modes: ChatMode[]; plan?: TripPlan }) => void
}

export function Welcome({ onPick }: Props) {
  return (
    <div className="welcome">
      <div className="welcome-logo">
        <img src="/logo.jpg" alt="" />
      </div>
      <h1>今天想去哪里？</h1>
      <p className="welcome-sub">
        选择能力后提问。智能出行可规划行程，并查询天气与路线、火车票、酒店房价和景点门票；多助手协作由出行管家校验出行时间，并按依赖并发调度行程、车票、天气、酒店、门票、搜索助手后汇总。
      </p>
      <div className="suggestion-grid">
        {SUGGESTIONS.map((suggestion) => (
          <button
            key={suggestion.title}
            type="button"
            className="suggestion-card"
            onClick={() =>
              onPick({ prompt: suggestion.prompt, modes: suggestion.modes, plan: suggestion.plan })
            }
          >
            <span className="suggestion-icon">{suggestion.icon}</span>
            <span>{suggestion.title}</span>
          </button>
        ))}
      </div>
    </div>
  )
}
