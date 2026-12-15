# 第 9 章 前端打磨与作者页

## 视觉与交互

- DeepSeek 风格：浅灰背景、居中窄栏、白色圆角卡片、蓝色强调；浅/深色主题（CSS 变量 + AntD ConfigProvider，localStorage 记忆）；
- 左侧会话栏：新建对话、按今天/昨天/更早分组、删除；移动端抽屉；
- 消息：用户右对齐、助手 Markdown 渲染（react-markdown + remark-gfm，不渲染 raw HTML）；
- 思考面板：`channel=thinking` 进入可折叠面板，完成后折叠为“已深度思考”；
- 工具轨迹：`tool_start/tool_end` 折叠时间线；
- 行程表单：选中“智能出行”展开城市/日期/人数/预算/节奏/兴趣；
- 停止生成、自动滚动（用户上滚时暂停）、额度过低/超限提示。

## 作者页 `/author`（公开）

- 内容来自 `src/features/author/data/resume.ts`，页面只负责渲染；
- 展示姓名、求职方向、数据亮点、技能、经历时间线、项目卡片、联系方式、教育经历；
- **仅在线**：无下载/打印按钮、无 docx/pdf 链接、不复制简历文件到 `public/`；
- `@media print` 隐藏正文并显示“简历仅在线展示”提示（已实测打印块存在）。

## 状态管理

- TanStack Query 管服务端状态（会话、额度）；Zustand 管 token/theme/模式选择；
- JWT 存 `sessionStorage`，请求拦截器统一加 Bearer；401 自动跳登录。

## 验收

- 停止生成后 Redis inflight 归零（已实测）；
- 打印预览只出现“仅在线展示”；
- 构建产物无密钥、无简历文件：

```bash
cd frontend && npm run build
grep -R "SILICONFLOW_API_KEY\|BAIDU_MAP_AK\|JWT_SECRET" dist && echo LEAK || echo ok
find dist -iname "*.docx" -o -iname "*.pdf" | grep . && echo LEAK || echo ok
```
