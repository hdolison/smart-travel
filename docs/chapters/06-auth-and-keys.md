# 第 6 章 登录、JWT 与统一密钥轮换

## 登录

- `POST /api/v1/auth/login`，body `{userId, secret}`；
- `userId` 校验 `[A-Za-z0-9_-]{2,32}`；
- `secret` 与 Redis `st:auth:access-key` 常量时间比较（`MessageDigest.isEqual`）；
- 首次启动无密钥时用 `INITIAL_ACCESS_KEY` 初始化，否则随机生成并打印一次；
- 成功返回 `{token, expiresIn, userId, quota}`（不套 envelope），JWT HS256 7 天，`JWT_SECRET` ≥32 字节。

## 安全配置

`SecurityConfig`：无状态、CSRF 关闭、CORS 仅放行配置源；放行登录、密钥轮换、健康检查、OpenAPI（仅 dev）；其余 `authenticated`；401/403 统一 ProblemDetail。

关键细节：async/error dispatch 必须放行（`DispatcherType.ASYNC/ERROR`），否则 SSE 出错后异步派发再被拦截，前端连接悬挂。

## 密钥轮换

- `POST /api/v1/internal/access-key/rotate`，按需求不做 JWT 鉴权，body 为 `{"accessKey":"..."}`；
- 防护：Redis 限流 2 次/分钟/IP、可选 `ROTATE_ALLOWED_IPS` 白名单、审计日志记录 IP 与 version；
- 轮换只影响后续登录，已签发 JWT 到期前仍有效（无状态 JWT 的明确取舍，见 ADR 0006）；
- `version` 是 Redis 中的轮换计数，目前只用于响应与审计，不参与 JWT 校验；
- 该路径不出现在前端，README 标注为练手级安全边界。

## 验收

```bash
# 错误密钥
curl -i -X POST localhost:8080/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"userId":"alice","secret":"wrong"}'          # 401

# 轮换（新密钥由调用方传入）
curl -s -X POST localhost:8080/api/v1/internal/access-key/rotate \
  -H 'Content-Type: application/json' \
  -d '{"accessKey":"<新密钥>"}'

# 旧密钥登录失败、新密钥成功；连点轮换第 3 次 429
```

登录页展示完整免责声明：面试演示、历史持久化、勿发送违法/隐私/机密信息、密钥找作者获取；页面不展示、不预填任何密钥。

## 面试讲解要点

讲“统一密钥 + JWT”的边界：演示场景下简化身份体系，但保留限流、白名单、审计与常量时间比较等真实工程实践。
