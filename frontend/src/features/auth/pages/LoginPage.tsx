import { LockOutlined, UserOutlined } from '@ant-design/icons'
import { Alert, Button, Form, Input } from 'antd'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError } from '../../../shared/api/http'
import { Disclaimer } from '../../../shared/ui/Disclaimer'
import { useAuthStore } from '../../../shared/store/auth'
import { login } from '../api'

interface LoginForm {
  userId: string
  secret: string
}

export function LoginPage() {
  const navigate = useNavigate()
  const setSession = useAuthStore((state) => state.setSession)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const onFinish = async (values: LoginForm) => {
    setLoading(true)
    setError(null)
    try {
      const result = await login(values.userId.trim(), values.secret)
      setSession(result.token, result.userId, result.quota)
      navigate('/chat', { replace: true })
    } catch (ex) {
      if (ex instanceof ApiError) {
        setError(ex.problem.detail || ex.problem.title || '登录失败')
      } else {
        setError('网络异常，请稍后重试')
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-page">
      <div className="login-brand">
        <img src="/logo.jpg" alt="智能出行" className="login-logo" />
        <h1>智能出行 Agent</h1>
        <p>智能行程规划 · 实时车票酒店门票 · 天气与路线 · 联网搜索</p>
      </div>

      <div className="login-card">
        <h2>登录体验</h2>
        <p className="login-hint">输入任意用户 ID 与作者提供的统一访问密钥。</p>
        {error && <Alert type="error" showIcon message={error} className="login-error" />}
        <Form<LoginForm> layout="vertical" onFinish={onFinish} requiredMark={false}>
          <Form.Item
            name="userId"
            label="用户 ID"
            rules={[
              { required: true, message: '请输入用户 ID' },
              { pattern: /^[A-Za-z0-9_-]{2,32}$/, message: '2-32 位字母、数字、下划线或短横线' },
            ]}
          >
            <Input prefix={<UserOutlined />} placeholder="例如 alice" autoComplete="username" />
          </Form.Item>
          <Form.Item
            name="secret"
            label="访问密钥"
            rules={[{ required: true, message: '请输入访问密钥' }]}
          >
            <Input.Password
              prefix={<LockOutlined />}
              placeholder="请向作者获取，不要填写其他密码"
              autoComplete="current-password"
            />
          </Form.Item>
          <Button type="primary" htmlType="submit" block size="large" loading={loading}>
            进入对话
          </Button>
        </Form>

        <Disclaimer variant="full" />

        <div className="login-footer">
          <Link to="/author">联系/招聘作者</Link>
          <span>·</span>
          <span>登录密钥请找作者获取</span>
        </div>
      </div>
    </div>
  )
}
