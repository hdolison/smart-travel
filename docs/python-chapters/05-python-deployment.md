# 第 5 章 Python 部署实战：Dockerfile、Compose 服务与本地排障

## 目标

把 `expert-team` 以生产级约束接入 Docker Compose：只读根文件系统、非 root、无权能、健康检查与资源限制；理解环境变量锚点如何复用主项目密钥；掌握不泄露密钥的排障方法。

## 本课代码地图

| 位置 | 作用 |
|---|---|
| `expert-team/Dockerfile:1-25` | 单阶段镜像：非 root 用户 10001、阿里云 pip 源、依赖层前置、HEALTHCHECK、uvicorn |
| `deploy/compose.yaml:25-41` | `x-expert-env` 锚点：集中注入 Python 服务所需环境变量 |
| `deploy/compose.yaml:294-321` | `expert-team` 服务：内网暴露 8001、只读、tmpfs、资源与安全限制 |
| `deploy/compose.yaml:342-406` | `backend` 服务及指向 `expert-team` 的 URL/token 环境变量（`403-405`） |
| `deploy/compose.yaml:440-463` | `frontend` 服务：唯一发布宿主机 80 端口的入口 |
| `deploy/compose.dev.yaml:33-35` | 开发环境把 `expert-team` 映射到宿主机 8001 |
| `deploy/.env.example:84-86` | `EXPERT_INTERNAL_TOKEN` 与 `EXPERT_TEAM_ENABLED` 示例 |
| `expert-team/app/main.py:114-131` | `lifespan` 日志降噪与启动组件日志 |
| `expert-team/app/tools/catalog.py:19-37` | `/health`、`/ready` 与组件布尔矩阵 |
| `expert-team/app/tools/mcp.py:72-109` | MCP 连接重试 3 次与 `unavailable` 告警 |

## 部署拓扑

```mermaid
flowchart TB
    U["浏览器 :80"] --> F["frontend Nginx :8080"]
    F --> B["backend Spring Boot :8080"]
    B -->|"EXPERT_TEAM_URL=http://expert-team:8001<br/>X-Internal-Token"| E["expert-team FastAPI :8001"]
    B --> DB[("MySQL 3306")]
    B --> RD[("Redis 6379")]
    B --> NC["Nacos 8848"]
    B --> MQ["RabbitMQ 5672"]
    B --> RW["rag-worker 8000"]
    B --> UK["china-travel-kit 8765"]
    B --> TR["train-mcp 8080"]
    E --> TR
    E --> UK
    E --> EXT["公网上游<br/>SiliconFlow / DeepSeek / 百度地图 / RollingGo"]
    classDef ext fill:#fff3cd,stroke:#d39e00;
    class EXT ext;
```

- 所有容器位于 `smart-travel-net` 内网；生产 Compose 中 `expert-team` 只 `expose: ["8001"]`，**不发布宿主机端口**，只有 `frontend` 映射 `${HTTP_PORT:-80}:8080`。
- `backend` 不把 `expert-team` 写入 `depends_on`：侧车故障不会阻塞 Java 启动，而由 Java 的 `/health` 预检缓存和 503 降级处理（第 9 章）。
- `deploy/compose.dev.yaml:33-35` 额外给 `expert-team` 加 `8001:8001` 端口映射，方便本地直接 curl/调试；生产仍保持内网访问。

## 镜像构建与运行时加固

```mermaid
flowchart LR
    subgraph BUILD["镜像构建层 Dockerfile"]
        direction TB
        B1["python:3.12-slim"] --> B2["创建 app 用户 uid/gid 10001"]
        B2 --> B3["COPY requirements.txt<br/>pip 阿里云镜像"]
        B3 --> B4["COPY app"]
        B4 --> B5["USER 10001<br/>HEALTHCHECK + uvicorn :8001"]
    end
    subgraph RUNTIME["运行时加固 Compose"]
        direction TB
        R1["read_only: true"] --> R2["tmpfs /tmp 256m"]
        R2 --> R3["cap_drop: ALL<br/>no-new-privileges"]
        R3 --> R4["mem_limit: 768m"]
        R4 --> R5["expose 8001 仅内网"]
    end
    B5 --> R1
```

- 依赖层 `requirements.txt` 放在源码层前，业务代码变更时可复用 pip 缓存层。
- `ENV PYTHONUNBUFFERED=1` 让 `print`/日志实时进入 `docker logs`；`PYTHONDONTWRITEBYTECODE=1` 避免只读文件系统写 `__pycache__`。
- 只读根文件系统下，应用只向 `/tmp` 和 `stdout` 写，所以 `tmpfs: /tmp:size=256m` 足够。

## 关键代码

### 1. Dockerfile

代码位置：`expert-team/Dockerfile:1-25`

```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin app

WORKDIR /app

COPY requirements.txt ./
RUN pip install -i https://mirrors.aliyun.com/pypi/simple/ -r requirements.txt

COPY app ./app

USER 10001

EXPOSE 8001

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=4)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
```

### 2. Compose 环境锚点

代码位置：`deploy/compose.yaml:25-41`

```yaml
x-expert-env: &expert-env
  EXPERT_INTERNAL_TOKEN: ${EXPERT_INTERNAL_TOKEN:-}
  EXPERT_SILICONFLOW_BASE_URL: ${SILICONFLOW_BASE_URL:-https://api.siliconflow.cn}
  EXPERT_SILICONFLOW_API_KEY: ${SILICONFLOW_API_KEY:-}
  EXPERT_MODEL: ${LLM_MODEL:-deepseek-ai/DeepSeek-V4.1-Flash}
  EXPERT_TRAIN_MCP_URL: http://train-mcp:8080
  EXPERT_BAIDU_MCP_URL: ${BAIDU_MCP_URL:-https://mcp.map.baidu.com}
  EXPERT_BAIDU_MAP_AK: ${BAIDU_MAP_AK:-}
  EXPERT_ROLLINGGO_MCP_ENABLED: ${ROLLINGGO_MCP_ENABLED:-false}
  EXPERT_ROLLINGGO_MCP_URL: ${ROLLINGGO_MCP_URL:-https://mcp.rollinggo.cn}
  EXPERT_ROLLINGGO_MCP_ENDPOINT: ${ROLLINGGO_MCP_ENDPOINT:-/mcp}
  EXPERT_ROLLINGGO_MCP_TOKEN: ${ROLLINGGO_MCP_TOKEN:-}
  EXPERT_CHINA_TRAVEL_KIT_URL: http://china-travel-kit:8765
  EXPERT_DEEPSEEK_API_KEY: ${DEEPSEEK_API_KEY:-}
  EXPERT_DEEPSEEK_BASE_URL: ${DEEPSEEK_BASE_URL:-https://api.deepseek.com}
  EXPERT_SEARCH_PROVIDER: ${SEARCH_PROVIDER:-deepseek}
  TZ: Asia/Shanghai
```

- 复用宿主 `.env` 已有的 `SILICONFLOW_*`、`BAIDU_*`、`ROLLINGGO_*`、`DEEPSEEK_*`，新增的只有内部通信 token；`EXPERT_INTERNAL_TOKEN` 与 Java 侧同名变量配对，随机 hex、UTF-8 无 BOM，不提交、不打印。
- 环境变量名与 `expert-team/app/config.py` 的 `Settings` 前缀对应（`EXPERT_*`）。

### 3. 服务定义与安全约束

代码位置：`deploy/compose.yaml:294-321`

```yaml
  expert-team:
    image: smart-travel/expert-team:local
    build:
      context: ../expert-team
      dockerfile: Dockerfile
    environment: *expert-env
    expose:
      - "8001"
    depends_on:
      train-mcp:
        condition: service_healthy
      china-travel-kit:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=4)"]
      interval: 30s
      timeout: 5s
      retries: 5
      start_period: 30s
    read_only: true
    tmpfs:
      - /tmp:size=256m
    mem_limit: 768m
    security_opt: ["no-new-privileges:true"]
    cap_drop: [ALL]
    stop_grace_period: 30s
    restart: unless-stopped
    networks: [smart-travel-net]
```

- `backend` 侧环境变量在 `deploy/compose.yaml:403-405`：`EXPERT_TEAM_URL: http://expert-team:8001`、`EXPERT_INTERNAL_TOKEN`、`EXPERT_TEAM_ENABLED`；两者必须使用同一个内部 token。
- `depends_on` 只等待 `train-mcp` 和 `china-travel-kit` 健康；百度/RollingGo 连接失败由启动期 MCP 加载容错处理。

### 4. 启动期容错与降级

```mermaid
flowchart TD
    S["容器启动 uvicorn app.main:app"] --> L["lifespan 启动"]
    L --> G["load_catalog 加载工具目录"]
    G --> H["china-travel-kit REST 规格<br/>DeepSeek 搜索规格"]
    H --> REG
    G --> P["asyncio.gather 并行加载三路 MCP"]
    P --> TR["train<br/>SSE"]
    P --> BA["baidu<br/>Streamable HTTP ?ak="]
    P --> RO["rollinggo<br/>Streamable HTTP + Bearer"]
    TR --> OK{"连接成功且有白名单工具?"}
    BA --> OK
    RO --> OK
    OK -->|是| REG["注册工具规格"]
    OK -->|"重试 3 次仍失败"| SKIP["该组返回空<br/>日志 MCP group unavailable"]
    REG --> COMP["计算 components 布尔矩阵"]
    SKIP --> COMP
    COMP --> HEALTH{"/health: model 已配置?"}
    HEALTH -->|是| H200["200 ok"]
    HEALTH -->|否| H503["503 unavailable"]
    COMP --> READY{"/ready: model 且至少一个旅行助手?"}
    READY -->|是| R200["200 ready"]
    READY -->|否| R503["503 not ready"]
```

- 启动加载入口在 `expert-team/app/tools/catalog.py:40-70`；三路 MCP 并行加载与每路 3 次重试在 `expert-team/app/tools/mcp.py:72-119`。
- 日志降噪在 `expert-team/app/main.py:116-122`：`httpx`、`httpx2`、`httpcore` 统一降到 `WARNING`，避免 INFO 日志把带 `ak=` 的百度 MCP URL 打出来。
- `/health` 成功条件是模型已配置（`main.py:75-83`），失败返回 503；Java `available()` 只认 200。`ROLLINGGO_MCP_ENABLED=false` 时 `hotel/ticket` 组件为 false，但服务仍正常启动；`/ready` 要求模型 + 至少一个旅行助手可用（`catalog.py:19-37`）。

## 本地命令与排障

```bash
cd deploy
docker compose --env-file .env up -d --build expert-team
docker compose --env-file .env exec -T expert-team python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8001/health').read().decode())"
docker compose --env-file .env logs --tail 100 expert-team | grep -iE "error|unavailable|cancel"
docker compose --env-file .env logs expert-team | grep -cE "ak=|Bearer |sk-"   # 应为 0
```

- 仅重建 sidecar 时可加 `--no-deps`，避免本机缺少其他服务镜像时触发额外拉取。
- 排障顺序：先看 `/health` 的 `components` 矩阵 → 看启动日志 `expert-team started: components=...` → 再看 `MCP group ... unavailable` 或 `client disconnected` / `expert stream cancelled`。
- 不在终端 `env`、`print` 任何 API Key / token；检查日志脱敏用 grep 计数即可，不要把日志原文整段贴到聊天或工单。

## 验收

- `docker compose ps` 中 `expert-team` 为 `healthy`；`/health` 的 `model=true`，启用的工具组对应组件为 true。
- `ROLLINGGO_MCP_ENABLED=false` 重建后健康响应应为 `hotel=false, ticket=false`，其余已配置组件为 true，且服务仍可处理请求。
- 停止 `expert-team` 后 Java 侧请求返回 503 `EXPERT_TEAM_UNAVAILABLE`，且不新增会话、不扣额度。
- 日志 grep 密钥标记计数为 0。

## 面试讲解要点

回答“Python 服务怎么上线才不像脚本”：镜像最小化与层缓存、非 root / 只读 / 清空 capabilities / 资源上限、健康检查与启动探针、仅内网暴露、密钥只从宿主 `.env` 注入、故障不阻断主服务而由预检降级。排障先看组件矩阵与结构化日志，再定位模型未配置、MCP 连接失败或上游超时，全过程不泄露密钥。
