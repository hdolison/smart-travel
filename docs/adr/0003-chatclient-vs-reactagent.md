# 0003 手写 ChatClient 编排，第 12 章再对照 ReactAgent

## 决策

用 `ChatModelPort` + `ToolCatalogPort` 手写一次流式编排；额度、SSE、工具轨迹、持久化完全可见。第 12 章再引入 Spring AI Alibaba `ReactAgent` 做进阶对照。

## 原因

- 教学项目需要展示 Agent 主循环、工具调用与流式事件，而不是把关键逻辑藏在框架黑盒里。
- 额度预检/结算、错误降级、部分消息持久化需要精确控制。

## 代价

- 需要自己处理工具预算、参数守卫、截断与取消。
- 未来若切换到框架 Agent，需要保留现有端口以降低迁移成本。
