# Runbook：部署与发布

## 首次部署

1. 服务器安装 Docker 与 Compose 插件；
2. `git clone` 仓库；
3. `cd deploy && cp .env.example .env && chmod 600 .env`，填写必填项（含 `NACOS_AUTH_TOKEN`、`BACKEND_UID/GID`）；
4. 回到仓库根目录执行 `make backend-jar`，生成 `deploy/app/backend.jar`；
5. `cd deploy && sudo sh prepare-dirs.sh`，创建宿主机数据/日志目录并修正权限；
6. `docker compose up -d --build`；
7. `docker compose ps` 等待全部 healthy（backend start_period 90s）。

## 版本更新

```bash
cd /path/to/smart-travel
make backend-jar
cd deploy
docker compose up -d --no-deps --force-recreate backend
docker compose ps
curl -fsS http://127.0.0.1:<HTTP_PORT>/healthz
```

前端或侧车更新：

```bash
cd deploy
docker compose up -d --build frontend china-travel-kit train-mcp
docker compose restart frontend   # 只改了 nginx.conf 时
```

回滚前保留上一份 `deploy/app/backend.jar`；替换回来后执行：

```bash
docker compose up -d --no-deps backend
```

## 发布后检查

- `http://<公网IP>/healthz` 200；`/actuator/health`（内网 exec）UP；
- 登录 → 发送一条纯聊天消息，SSE 逐帧返回；
- 选“智能搜索”验证 `meta.searchFallback`；
- `docker compose logs backend --since 5m | grep -i error`；
- `deploy/data/`、`deploy/logs/` 有写入。
