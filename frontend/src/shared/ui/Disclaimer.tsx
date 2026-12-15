import { Alert } from 'antd'

const FULL_TEXT =
  '本网站只是作者用于面试的作品演示，已实现对话历史持久化。请勿发送任何涉及违法、个人隐私、机密的信息。登录密钥请找作者获取。'

const COMPACT_TEXT = '演示作品，对话会持久化到数据库，请勿发送违法、隐私或机密信息。'

interface Props {
  variant?: 'full' | 'compact'
}

export function Disclaimer({ variant = 'compact' }: Props) {
  const message = variant === 'full' ? FULL_TEXT : COMPACT_TEXT
  return (
    <Alert
      className="disclaimer"
      type="warning"
      showIcon
      message={message}
      action={
        <a href="/author" className="disclaimer-link">
          联系/招聘作者
        </a>
      }
    />
  )
}

export const DISCLAIMER_TEXT = FULL_TEXT
