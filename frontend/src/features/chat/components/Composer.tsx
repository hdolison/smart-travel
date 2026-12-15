import { ArrowUpOutlined, StopOutlined } from '@ant-design/icons'
import { Button, Input } from 'antd'

interface Props {
  value: string
  onChange: (value: string) => void
  onSend: () => void
  onStop: () => void
  streaming: boolean
}

export function Composer({ value, onChange, onSend, onStop, streaming }: Props) {
  return (
    <div className="composer">
      <Input.TextArea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="想去哪里？说说你的城市、日期和偏好…"
        autoSize={{ minRows: 2, maxRows: 6 }}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault()
            if (!streaming) {
              onSend()
            }
          }
        }}
      />
      <div className="composer-actions">
        <span className="composer-hint">Enter 发送 · Shift + Enter 换行</span>
        {streaming ? (
          <Button danger icon={<StopOutlined />} onClick={onStop}>
            停止生成
          </Button>
        ) : (
          <Button
            type="primary"
            shape="circle"
            size="large"
            icon={<ArrowUpOutlined />}
            disabled={!value.trim()}
            onClick={onSend}
            aria-label="发送"
          />
        )}
      </div>
    </div>
  )
}
