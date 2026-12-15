# 0005 额度用 Redis Lua + 单飞锁

## 决策

- `st:quota:used:{userId}` 永久累计。
- `st:quota:inflight:{userId}` 存当前 requestId，TTL 10 分钟。
- `acquire` 在 Lua 中原子检查额度并占锁；同用户并发返回 409。
- `settle` 校验 requestId 后 `INCRBY` 并释放锁；`finally` 幂等调用一次。

## 原因

- 流式 token 用量只有结束时才知道，先占锁可防止同用户并发超扣。
- Lua 保证检查与写入的原子性。
- 白名单用户跳过额度判断但仍统计用量。

## 代价

- 进程崩溃可能留下锁，依赖 TTL 自动释放。
- 用量按 total tokens 计；API 不返回 usage 时用 jtokkit 估算并标记 `ESTIMATE`。
