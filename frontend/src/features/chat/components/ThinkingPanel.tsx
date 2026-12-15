import { useEffect, useState } from 'react'

interface Props {
  thinking: string
  streaming: boolean
}

export function ThinkingPanel({ thinking, streaming }: Props) {
  const [open, setOpen] = useState(true)

  useEffect(() => {
    if (!streaming) {
      setOpen(false)
    }
  }, [streaming])

  if (!thinking.trim()) {
    return null
  }

  return (
    <details
      className="thinking-panel"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>{streaming ? '正在深度思考…' : '已深度思考'}</summary>
      <div className="thinking-body">{thinking}</div>
    </details>
  )
}
