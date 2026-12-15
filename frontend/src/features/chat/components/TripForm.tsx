import { AutoComplete, DatePicker, InputNumber, Select } from 'antd'
import dayjs, { type Dayjs } from 'dayjs'
import type { TripPlan } from '../../../shared/api/types'

const INTERESTS = ['自然风光', '人文历史', '美食', '亲子', '拍照', '博物馆', '夜游', '购物']
const CITY_OPTIONS = [
  '北京', '上海', '广州', '深圳', '杭州', '成都', '重庆', '西安', '南京', '苏州',
  '长沙', '武汉', '厦门', '青岛', '昆明', '三亚', '桂林', '丽江', '张家界', '哈尔滨',
]

const BUDGET_LABELS: Record<string, string> = { budget: '经济', moderate: '中等', comfortable: '舒适' }
const PACE_LABELS: Record<string, string> = { relaxed: '轻松', balanced: '适中', full: '紧凑' }

export function buildTripPrompt(plan: TripPlan): string {
  if (!plan.city && !plan.departureCity && !plan.startDate && !plan.endDate) {
    return ''
  }
  const days =
    plan.startDate && plan.endDate
      ? dayjs(plan.endDate).diff(dayjs(plan.startDate), 'day') + 1
      : 0
  const destination = plan.city || '目的地'
  const dateRange =
    plan.startDate && plan.endDate
      ? `${plan.startDate} 至 ${plan.endDate}`
      : plan.startDate
        ? `${plan.startDate} 出发`
        : ''
  const origin = plan.departureCity ? `从${plan.departureCity}出发到` : ''
  const head = `帮我规划${origin}${destination}${dateRange ? ` ${dateRange}` : ''}${days > 0 ? ` 的 ${days} 天` : '的'}行程`
  const parts = [
    head,
    `${plan.travelers ?? 1} 人`,
    `${BUDGET_LABELS[plan.budget ?? 'moderate'] ?? '中等'}预算`,
    `节奏${PACE_LABELS[plan.pace ?? 'balanced'] ?? '适中'}`,
  ]
  if (plan.interests?.length) {
    parts.push(`兴趣：${plan.interests.join('、')}`)
  }
  return `${parts.join('，')}。`
}

interface Props {
  value: TripPlan
  onChange: (plan: TripPlan) => void
}

export function TripForm({ value, onChange }: Props) {
  const range: [Dayjs | null, Dayjs | null] | null =
    value.startDate || value.endDate
      ? [value.startDate ? dayjs(value.startDate) : null, value.endDate ? dayjs(value.endDate) : null]
      : null

  const patch = (next: Partial<TripPlan>) => onChange({ ...value, ...next })

  return (
    <div className="trip-form">
      <div className="trip-row">
        <label>
          出发城市
          <AutoComplete
            allowClear
            placeholder="例如 广州"
            value={value.departureCity}
            options={CITY_OPTIONS.map((city) => ({ label: city, value: city }))}
            onChange={(departureCity) => patch({ departureCity: departureCity || undefined })}
            style={{ width: 120 }}
          />
        </label>
        <label>
          目的地
          <AutoComplete
            allowClear
            placeholder="例如 杭州"
            value={value.city}
            options={CITY_OPTIONS.map((city) => ({ label: city, value: city }))}
            onChange={(city) => patch({ city: city || undefined })}
            style={{ width: 120 }}
          />
        </label>
        <label>
          日期
          <DatePicker.RangePicker
            allowEmpty={[true, true]}
            value={range}
            onChange={(dates) =>
              patch({
                startDate: dates?.[0] ? dates[0].format('YYYY-MM-DD') : undefined,
                endDate: dates?.[1] ? dates[1].format('YYYY-MM-DD') : undefined,
              })
            }
            style={{ width: 240 }}
          />
        </label>
        <label>
          人数
          <InputNumber
            min={1}
            max={20}
            value={value.travelers ?? 1}
            onChange={(travelers) => patch({ travelers: travelers ?? 1 })}
            style={{ width: 80 }}
          />
        </label>
      </div>
      <div className="trip-row">
        <label>
          预算
          <Select
            value={value.budget ?? 'moderate'}
            onChange={(budget) => patch({ budget })}
            options={[
              { label: '经济', value: 'budget' },
              { label: '中等', value: 'moderate' },
              { label: '舒适', value: 'comfortable' },
            ]}
            style={{ width: 100 }}
          />
        </label>
        <label>
          节奏
          <Select
            value={value.pace ?? 'balanced'}
            onChange={(pace) => patch({ pace })}
            options={[
              { label: '轻松', value: 'relaxed' },
              { label: '适中', value: 'balanced' },
              { label: '紧凑', value: 'full' },
            ]}
            style={{ width: 100 }}
          />
        </label>
        <label className="trip-interests">
          兴趣
          <Select
            mode="multiple"
            allowClear
            placeholder="可多选"
            value={value.interests ?? []}
            onChange={(interests) => patch({ interests })}
            options={INTERESTS.map((item) => ({ label: item, value: item }))}
            style={{ minWidth: 260 }}
          />
        </label>
      </div>
    </div>
  )
}
