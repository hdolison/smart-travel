# 第 7 章 会话与消息持久化

## 表结构（`V1__init.sql`）

- `conversation`：`user_id`、标题、最近模式、城市/日期、软删除；
- `chat_message`：角色、正文、thinking、模式、工具轨迹 JSON、tokens、状态（OK/PARTIAL/ERROR），`UNIQUE(conversation_id, seq)`；
- `token_usage`：每请求流水（request_id 唯一、prompt/completion/reasoning/total、source）；
- `user_account`：登录 upsert、`last_login_at`。

## 写入时机（短事务）

1. 请求开始：先落 user 消息（独立事务），再开始流式；
2. LLM/MCP 长调用**不包**数据库事务；
3. 流结束（正常/异常/取消）：结算额度、落 assistant 消息与 usage，全部在 finally 中幂等执行。

## 上下文构造

- 取最近 20 条消息，用 jtokkit 估算裁剪到约 6000 tokens；
- 系统提示不落库，按模式在请求时组合；
- 中断/异常也会保存已生成内容，`status=PARTIAL/ERROR`。

## API

- `GET /api/v1/conversations?page=1&size=20`
- `GET /api/v1/conversations/{id}/messages?page=1&size=50`
- `DELETE /api/v1/conversations/{id}`（软删除）
- 分页统一 `PageResponse<T>`，`size` 上限 100。

## 验收

- 刷新页面后历史仍在；第二轮对话能引用第一轮内容；
- Controller 不暴露 Entity（DTO + MapStruct）；
- 停止生成后 assistant 消息状态正确。

## 面试讲解要点

讲“长调用不占事务 + finally 幂等收尾”：LLM 分钟级调用放在数据库事务里会拖垮连接池。
