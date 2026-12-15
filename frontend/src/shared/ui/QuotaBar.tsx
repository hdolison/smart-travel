import { Progress, Tooltip } from 'antd'
import type { Quota } from '../api/types'

interface Props {
  quota: Quota | null
  compact?: boolean
}

function format(value: number) {
  if (value >= 10000) {
    return `${(value / 1000).toFixed(1)}k`
  }
  return String(value)
}

export function QuotaBar({ quota, compact = false }: Props) {
  if (!quota) {
    return null
  }
  if (quota.unlimited) {
    return <div className="quota-line">额度：不限量（白名单用户）</div>
  }
  const percent = quota.limit > 0 ? Math.min(100, (quota.used / quota.limit) * 100) : 0
  return (
    <Tooltip title={`已用 ${quota.used.toLocaleString()} / ${quota.limit.toLocaleString()} tokens`}>
      <div className={`quota-block${compact ? ' compact' : ''}`}>
        <div className="quota-line">
          体验额度 {format(quota.used)} / {format(quota.limit)}
        </div>
        <Progress percent={percent} showInfo={false} size="small" strokeColor="#4d6bfe" />
      </div>
    </Tooltip>
  )
}
