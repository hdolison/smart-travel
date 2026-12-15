import { CheckCircleOutlined, LoadingOutlined, WarningOutlined } from '@ant-design/icons'
import type { ToolTrace as ToolTraceItem } from '../../../shared/api/types'

interface Props {
  tools: ToolTraceItem[]
  streaming: boolean
}

export function ToolTrace({ tools, streaming }: Props) {
  if (tools.length === 0) {
    return null
  }
  const names = Array.from(new Set(tools.map((tool) => tool.tool)))
  return (
    <details className="tool-trace">
      <summary>
        {streaming ? <LoadingOutlined /> : <CheckCircleOutlined />} 工具调用 · {names.length} 个
      </summary>
      <ul>
        {tools.map((tool, index) => (
          <li key={`${tool.tool}-${index}`}>
            <span className="tool-name">{tool.tool}</span>
            {tool.ok === undefined ? (
              <span className="tool-pending">进行中</span>
            ) : tool.ok ? (
              <span className="tool-ok">
                <CheckCircleOutlined /> {tool.ms ?? 0} ms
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
    </details>
  )
}
