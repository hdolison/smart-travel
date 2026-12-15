# Runbook：回滚

适用：新版本发布后健康检查失败、登录/SSE 异常、MCP 初始化失败。

## 快速回滚（后端 jar）

发布前保留上一份 jar：

```bash
cd deploy
cp app/backend.jar app/backend.jar.previous
```

回滚时替换并只重启 backend：

```bash
cd deploy
cp app/backend.jar.previous app/backend.jar
docker compose up -d --no-deps --force-recreate backend
docker compose ps
```

## 回滚前端 / 侧车

```bash
cd /path/to/smart-travel
git checkout <上一个稳定提交> -- frontend tools/china-travel-kit deploy/train-mcp
cd deploy
docker compose up -d --build frontend china-travel-kit train-mcp
```

## Nacos 配置回滚

在控制台恢复配置历史版本（配置详情 → 历史版本 → 回滚），新请求立即生效，无需重启；但缓存了配置的 Bean 仍可能需要重启。

## 回滚后验证

1. `docker compose ps` 全部 healthy；
2. 登录并发送消息，SSE 正常；
3. 检查 Flyway 未出现版本回退（新版本若含迁移，回滚 jar 不会自动回退 schema，必要时人工处理）。

## 注意

- 不要 `docker compose down -v`；当前数据在宿主机 `deploy/data/`，但 `-v` 仍会删除仍在使用的命名卷并造成容器重建；
- 数据库迁移只做向前兼容变更，避免回滚时代码与 schema 不匹配。
