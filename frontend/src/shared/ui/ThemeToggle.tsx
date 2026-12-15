import { MoonOutlined, SunOutlined } from '@ant-design/icons'
import { Button, Tooltip } from 'antd'
import { useThemeStore } from '../store/theme'

export function ThemeToggle() {
  const mode = useThemeStore((state) => state.mode)
  const toggle = useThemeStore((state) => state.toggle)
  return (
    <Tooltip title={mode === 'light' ? '切换深色模式' : '切换浅色模式'}>
      <Button
        type="text"
        shape="circle"
        aria-label="切换主题"
        icon={mode === 'light' ? <MoonOutlined /> : <SunOutlined />}
        onClick={toggle}
      />
    </Tooltip>
  )
}
