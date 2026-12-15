# 腾讯云 CVM 部署手册（公网 IP 直连版）

## 1. 规格与网络

- 推荐 4C8G、50G SSD、Ubuntu 22.04/24.04。
- 安全组只开放 22、80（以后要 HTTPS 再加 443）；不要开放 3306/6379/8848/8080。
- 不使用域名，直接访问 `http://<公网IP>`；该 IP 在云主机重启后保持不变。
- Nginx 使用 `server_name _`，不绑定任何域名，任意 Host 都会落到站点。

## 2. 安装 Docker

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$USER"
# 重新登录后
docker version && docker compose version
```

## 3. 获取代码与配置

```bash
git clone <your-repo> smart-travel
cd smart-travel/deploy
cp .env.example .env
chmod 600 .env
```

`.env` 至少填写：

```dotenv
SILICONFLOW_API_KEY=...
BAIDU_MAP_AK=...
INITIAL_ACCESS_KEY=<随机 32+ 字符>
JWT_SECRET=<随机 32+ 字节>
DEEPSEEK_API_KEY=...            # 可选
ROTATE_ALLOWED_IPS=<你的出口 IP> # 建议
NACOS_AUTH_TOKEN=<openssl rand -base64 32>  # Nacos 3.x 必填，不填容器直接退出
HTTP_PORT=80
BACKEND_UID=1000
BACKEND_GID=1000
```

随机值可用 `openssl rand -base64 48`。

## 4. 宿主机挂载目录

所有运行数据都在 `deploy/` 下，容器重建不会丢：

```text
deploy/
├── app/backend.jar          # 后端 jar，由 make backend-jar 生成
├── config/mysql/my.cnf      # MySQL 配置
├── config/redis/redis.conf  # Redis 配置
├── data/mysql/              # MySQL 数据
├── data/redis/              # Redis AOF/RDB
├── data/nacos/              # Nacos Derby 数据
├── logs/backend/            # Spring Boot 文件日志
├── logs/mysql/              # MySQL error/slow log
├── logs/redis/              # Redis 日志
├── logs/nacos/              # Nacos 日志
└── logs/nginx/              # Nginx access/error log
```

首次启动前创建目录并修正容器用户权限：

```bash
sudo sh prepare-dirs.sh
```

如果从旧的命名卷切换过来，旧 `mysql-data/redis-data/nacos-data` 里的数据不会自动出现在宿主机目录；需要保留旧数据时先导出/复制，再启动新配置。

## 5. 构建 jar 与启动

后端 Compose 不再在容器里构建，而是直接挂载宿主机 jar：

```bash
cd /path/to/smart-travel/backend
mvn -DskipTests package
mkdir -p ../deploy/app
cp target/smart-travel-agent-*.jar ../deploy/app/backend.jar
cd ../deploy
sudo sh prepare-dirs.sh
docker compose up -d --build
docker compose ps
```

也可以在仓库根目录执行 `make backend-jar`。

`--build` 只重建 frontend、china-travel-kit、train-mcp；backend 使用 `eclipse-temurin:21-jre-alpine` + 挂载 jar，不参与镜像构建。

启动后：

```bash
curl -fsS http://127.0.0.1/healthz
docker compose exec backend wget -qO- http://127.0.0.1:8080/actuator/health
docker compose logs --tail=100 backend
```

首个启动时 `nacos-init` 会把 `deploy/nacos/smart-travel.yaml` 发布到 Nacos。若失败，进入 Nacos 控制台手工导入（控制台仅通过 SSH 隧道或 `compose.dev.yaml` 临时映射访问，不要暴露公网）。

## 6. HTTPS（可选）

当前按公网 IP + HTTP 运行，不需要域名和证书。

以后要 HTTPS，推荐在 CVM 前面加腾讯云 CLB 终止 TLS，或使用 Caddy/宿主机 Nginx 终止 TLS，再把 HTTP 转发到 frontend 容器的 8080。不要让非 root 的 frontend Nginx 直接监听 443。

## 7. 备份

当前按需求未配置 MySQL/Redis 自动备份；数据已经落在宿主机 `deploy/data/`，需要时自行对目录或 SQL 做备份。

- Redis 开了 AOF，数据在 `deploy/data/redis/`。
- MySQL 数据在 `deploy/data/mysql/`。
- Nacos 数据在 `deploy/data/nacos/`。
- `.env` 只在服务器保存，不进入镜像与 git。

## 8. 更新与回滚

后端代码更新：

```bash
cd /path/to/smart-travel
make backend-jar
cd deploy
docker compose up -d --no-deps --force-recreate backend
```

前端/侧车更新：

```bash
cd deploy
docker compose up -d --build frontend china-travel-kit train-mcp
docker compose restart frontend   # 只改了 nginx.conf 时
```

回滚：保留上一份 `deploy/app/backend.jar` 并替换回来，再 `docker compose up -d --no-deps --force-recreate backend`；数据库迁移使用 Flyway，回滚前先确认 schema 兼容。

## 9. 密钥轮换

```bash
curl -X POST http://127.0.0.1/api/v1/internal/access-key/rotate \
  -H 'Content-Type: application/json' \
  -d '{"accessKey":"<新密钥>"}'
```

该接口按需求无 JWT 鉴权；务必配置 `ROTATE_ALLOWED_IPS`。轮换只影响后续登录，已签发 JWT 到期前仍有效。

## 10. 上线检查

- [ ] `http://<公网IP>` 可打开，`/healthz` 返回 ok。
- [ ] 登录页免责声明完整展示，页面与构建产物不含 Key。
- [ ] 未登录访问 `/author` 正常，无下载/打印入口。
- [ ] 纯聊天无 `tool_start`；智能出行触发旅行/地图工具。
- [ ] SSE 经公网逐帧输出，无缓冲。
- [ ] `docker compose exec backend wget -qO- http://127.0.0.1:8080/actuator/health` 为 UP。
- [ ] Redis `st:quota:inflight:{userId}` 在请求结束后为 0。
- [ ] `deploy/data/` 与 `deploy/logs/` 有实际文件写入，容器重建后仍保留。
