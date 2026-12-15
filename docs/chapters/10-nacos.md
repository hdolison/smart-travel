# 第 10 章 Nacos 配置中心

## 部署形态

- `nacos/nacos-server:v3.0.3`，`MODE=standalone`，Derby 持久化到卷；
- **Nacos 3.x 必须提供** `NACOS_AUTH_TOKEN`（Base64，解 Base64 后 ≥32 字节），否则容器直接退出；即使 `NACOS_AUTH_ENABLE=false` 也必须设置；
- 控制台不对外发布端口，生产只经 SSH 隧道访问；
- 生产建议 `NACOS_AUTH_ENABLE=true` + 身份 key/value。

## 后端接入

`application-docker.yml`：

```yaml
spring:
  config:
    import: nacos:smart-travel.yaml?group=DEFAULT_GROUP&refreshEnabled=true
  cloud:
    nacos:
      config:
        server-addr: ${NACOS_ADDR:nacos:8848}
```

`AppProperties` 绑定 `app.*`，模式白名单、提示词、额度上限都可热更新；模型 options 每次请求现读，避免依赖 `spring.ai.*` 热更新。

## 配置发布

`deploy/nacos/init-config.sh` 在 Nacos health 后 POST `/nacos/v1/cs/configs`，30 次重试；`compose.yaml` 中 `nacos-init` 一次性容器调用它（依赖 `service_healthy`）。已对 3.0.3 实测：发布成功、GET 可读回。

> 注意：`/nacos/v1/console/health/*` 在 Nacos 3.x 返回 410，健康检查请用 TCP 探测（compose 已如此配置）。

## 动态刷新验收（已实测）

1. 控制台或 API 把 `app.quota.default-limit` 从 200000 改成 123456；
2. 不重启，`GET /api/v1/auth/me` 立即返回 `limit=123456`；
3. 恢复原值同样即时生效。

## 密钥边界

`SILICONFLOW_API_KEY`、`DEEPSEEK_API_KEY`、`BAIDU_MAP_AK`、`JWT_SECRET`、数据库密码只走环境变量，不写入 Nacos。

## 面试讲解要点

讲“配置中心解决什么”：不发版调提示词/额度/工具白名单；以及 Nacos 3.x 的认证迁移注意点。
