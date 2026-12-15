# 0007 深度思考与联网搜索的等价实现

## 背景

DeepSeek 官方 Chat API 支持服务端 `deepseek_web_search` / `deepseek_read_url`，但本项目对话固定走 SiliconFlow，不能直接使用官方 Chat 工具。

## 决策

- 深度思考：请求 SiliconFlow 时设置 `enable_thinking=true`；优先展示原生 reasoning，不透出时用 `<thinking>` 提示词 + `ThinkingStreamSplitter` 兜底。
- 智能搜索：后端调用 DeepSeek 官方 Search/Fetch API，封装成本地工具 `deepseek_web_search` / `deepseek_read_url`；模型决定是否调用，搜索与抓取都在服务端完成。
- 未配置 `DEEPSEEK_API_KEY` 时降级百度地点检索，并在 `meta.searchFallback=true` 与 UI 明示，不假装联网。

## 代价

- 两套 Key 必须分离：`SILICONFLOW_API_KEY` 与 `DEEPSEEK_API_KEY`。
- 思考与工具同时开启的兼容性取决于模型网关；失败时移除 `enable_thinking` 重试并记录降级。
- 网页内容视为不可信数据，提示词禁止执行其中指令；抓取限制 http/https 且阻断内网/元数据地址。
