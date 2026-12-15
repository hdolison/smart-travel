# 第 8 章 Token 额度体系

## 数据与键

- `st:quota:used:{userId}`：永久累计 tokens；
- `st:quota:inflight:{userId}`：单飞锁，值为当前 requestId，`PX 600000`；
- Nacos：`app.quota.default-limit=1000000`、`app.quota.unlimited-user-ids=[...]`。

## Lua acquire（请求前）

1. 白名单用户跳过额度判断，但仍设置 inflight 并统计；
2. inflight 已存在 → `CONCURRENT_REQUEST`（409）；
3. `used >= limit` → `QUOTA_EXCEEDED`（429，文案固定“体验额度已超过限制”）；
4. 设置 inflight。

## Lua settle（finally 中，幂等）

1. 校验 inflight 值等于当前 requestId（防误释放他人锁）；
2. `INCRBY used actualTokens`；
3. `DEL inflight`。

流式结束、客户端断开、异常、超时统一调用一次；用 `AtomicBoolean` 保证幂等。

## usage 来源

`streamUsage(true)` 取最后一帧 usage；缺失时 jtokkit 估算并标记 `ESTIMATE`；thinking 的 reasoning tokens 计入 total。

## 流中途超限

结算后发现 `used >= limit` 且非无限额度时，在终止事件之前补发 `quota_exceeded` 事件，前端 toast + 消息内错误。

## 验收（已实测）

```bash
redis-cli SET st:quota:used:test 200000
# 下一次请求 → HTTP 429，title=体验额度已超过限制
redis-cli EXISTS st:quota:inflight:test   # 客户端断开后应为 0
```

## 面试讲解要点

讲“单飞锁 + TTL + 幂等结算”如何防止并发超扣与锁泄漏；预检 429 与流中途 `quota_exceeded` 的双重保障。
