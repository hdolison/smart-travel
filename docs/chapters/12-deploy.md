# 第 12 章 腾讯云部署与运行

## 目标形态

单台 CVM（推荐 4C8G / 50G SSD / Ubuntu 22.04+），安全组仅开 22/80/443；Docker + Compose 拉起全部服务；HTTPS 由腾讯云证书 + 挂载到 Nginx，或前置 Caddy。

完整步骤见 `deploy/tencent-cloud.md`，本章只列关键节点与验证。

## 上线流程

```bash
git clone <repo> smart-travel && cd smart-travel/deploy
cp .env.example .env && chmod 600 .env
# 填写：SILICONFLOW_API_KEY、BAIDU_MAP_AK、INITIAL_ACCESS_KEY、JWT_SECRET、NACOS_AUTH_TOKEN
docker compose up -d --build
docker compose ps          # 全部 healthy
```

## 验收清单

- 公网 HTTPS 可登录并生成行程；
- 未登录访问 `/author` 正常；
- `/actuator/health` 只暴露 health/info；
- SSE 经公网反代不缓冲（curl -N 逐帧）；
- 密钥轮换后新密钥生效、旧 JWT 到期前仍可用；
- 备份：MySQL 每日 `mysqldump` + 压缩保留 7 天；Redis AOF；卷快照；
- 回滚：保留上一版本镜像 tag，`docker compose up -d` 切换；
- CI：后端 `mvn test` + 前端 typecheck/build + compose config + 镜像构建。

## 运维 runbook

见 `docs/runbooks/`：部署、回滚、密钥轮换、备份恢复。

## 成本与容量提示

- 2C4G 跑 Nacos+MySQL+JVM 风险高，优先 4C8G；
- 内存上限已在 compose 中限制；观察 OOM 时先调 backend 的 `MaxRAMPercentage`；
- 免费额度演示：默认 20 万 tokens/用户，可在 Nacos 调整或加白名单。

## 面试讲解要点

讲“从本地到线上要补什么”：TLS、安全组、密钥管理、备份演练、回滚策略与可观测性，而不是只讲功能。
