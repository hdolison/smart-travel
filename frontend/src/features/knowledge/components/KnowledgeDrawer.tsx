import { BookOutlined } from '@ant-design/icons'
import { Drawer, Tabs } from 'antd'
import { DocumentPanel } from './DocumentPanel'
import { HistoryPanel } from './HistoryPanel'

interface Props {
  open: boolean
  onClose: () => void
}

export function KnowledgeDrawer({ open, onClose }: Props) {
  return (
    <Drawer
      title={
        <span className="knowledge-drawer-title">
          <BookOutlined /> 我的知识库
        </span>
      }
      placement="right"
      width="min(560px, 100vw)"
      open={open}
      onClose={onClose}
      destroyOnClose
      className="knowledge-drawer"
    >
      <Tabs
        defaultActiveKey="documents"
        items={[
          {
            key: 'documents',
            label: '我的文件',
            children: <DocumentPanel />,
          },
          {
            key: 'history',
            label: '上传历史',
            children: <HistoryPanel />,
          },
        ]}
      />
    </Drawer>
  )
}
