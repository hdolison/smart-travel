# Runbook：登录密钥轮换

统一访问密钥存在 Redis `st:auth:access-key`，通过无 JWT 鉴权的轮换接口更换。

## 方式一：接口轮换（推荐）

在服务器本机执行（接口有 2 次/分钟/IP 限流，可选 `ROTATE_ALLOWED_IPS` 白名单）：

```bash
curl -s -X POST http://127.0.0.1:<HTTP_PORT>/api/v1/internal/access-key/rotate \
  -H 'Content-Type: application/json' \
  -d '{"accessKey":"<新密钥>"}' | jq
# -> {"accessKey":"<新密钥>","version":N,"rotatedAt":"..."}
```

新密钥由调用方在请求体中传入，并原样写入 Redis。

## 方式二：直接写 Redis（应急）

```bash
docker compose exec redis redis-cli SET st:auth:access-key '<新密钥>'
```

## 生效范围

- 只影响后续登录；已签发 JWT 到期前仍有效（无状态 JWT 取舍，见 ADR 0006）；
- 如怀疑 JWT 泄露，需同时更换 `JWT_SECRET` 并重启 backend，使全部旧 JWT 失效。

## 操作后

- 确认旧密钥登录返回 401、新密钥登录成功；
- 不要在前端页面或聊天记录中传递密钥；
- 审计：轮换接口日志包含来源 IP 与 version，检查异常来源。
