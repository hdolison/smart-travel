# 第 11 章 Docker 打包与 Compose

## 镜像

- 后端多阶段：`maven:3.9-eclipse-temurin-21` 构建 → `eclipse-temurin:21-jre-alpine` 运行；非 root 用户；`-XX:MaxRAMPercentage=70 -XX:+UseG1GC -XX:+ExitOnOutOfMemoryError`；`wget` 健康检查；
  - 构建阶段挂阿里云 Maven 镜像（`backend/docker/settings.xml`），国内网络依赖下载从超时变为数分钟。
- 前端多阶段：`node:24-alpine` 构建 → `nginxinc/nginx-unprivileged:1.27-alpine`（8080 端口，非 root）；
- `.dockerignore` 排除 target/node_modules/.env。

## Nginx（SSE 关键）

```nginx
location /api/ {
    proxy_pass http://backend:8080;
    proxy_http_version 1.1;
    proxy_buffering off;
    proxy_read_timeout 300s;
    add_header X-Accel-Buffering no;
    proxy_set_header Origin "";
}
```

其余：SPA fallback、`/healthz`、静态资源长缓存、安全响应头、拒绝隐藏文件。

## Compose（`deploy/compose.yaml`）

8 个服务：mysql、redis、nacos、nacos-init（一次性）、china-travel-kit、train-mcp、backend、frontend。

- 仅 frontend 发布 `${HTTP_PORT:-80}`；其余内网 `expose`；
- backend 依赖 mysql/redis healthy、nacos-init 成功、china-travel-kit healthy、train-mcp healthy；
- 内存限制：backend 2g、mysql 1g、nacos 1g、train-mcp 256m；
- `security_opt: no-new-privileges`、`cap_drop: ALL`、`init: true`、`restart: unless-stopped`；
- 本地调试叠加 `compose.dev.yaml` 暴露 3306/6379/8848/8849/8765/18080。

## 已实测

- `docker compose --env-file .env config` 通过；
- `docker compose up -d --build` 后六个常驻服务全部 healthy；
- 经 Nginx 完成登录、`/auth/me`、SSE 逐帧（meta→usage→error），`proxy_buffering off` 生效；
- 后端容器内 Nacos 配置导入、Flyway、百度 MCP（协议 2025-06-18）正常；
- 12306 MCP sidecar healthy，后端经 SSE 发现 4 个火车票工具并完成真实余票查询。

## 面试讲解要点

讲“SSE + 反向代理”的坑：缓冲与超时默认值会让流式变批量；以及非 root、健康检查、cap_drop 等容器基线。
