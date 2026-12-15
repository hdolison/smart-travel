# 第 2 章 读懂可上线 Python 服务：rag-worker 导览

## 目标
通过 `rag-worker/` 掌握可上线 Python 服务最小骨架：配置类、组合根、生命周期、健康检查、内部鉴权与容器安全基线；`expert-team/` 完全同构。

## 关键代码
配置：`rag-worker/app/config.py`（`env_prefix="RAG_"` 把 `RAG_INTERNAL_TOKEN` 映射到 `internal_token`；`extra="ignore"` 容忍注入变量；`lru_cache` 单例）
```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RAG_", extra="ignore")
    rabbit_url: str = "amqp://guest:guest@rabbitmq:5672/%2F"
    internal_token: str = "change-me"

@lru_cache
def get_settings() -> Settings:
    return Settings()
```
应用与生命周期：`rag-worker/app/main.py`
```python
@asynccontextmanager
async def lifespan(_: FastAPI):
    worker.start()          # 开数据库、建桶、启动 Rabbit 消费者
    try:
        yield
    finally:
        worker.stop()       # 优雅停止消费者与连接

app = FastAPI(title="smart-travel-rag-worker", lifespan=lifespan)

@app.post("/internal/recall", response_model=RecallResponse)
def recall(req: RecallRequest, x_internal_token: str = Header(default="")) -> RecallResponse:
    if not hmac.compare_digest(x_internal_token, settings.internal_token):
        raise HTTPException(status_code=401, detail="invalid internal token")
```
- `Worker` 是组合根，显式组装 storage/database/embedder/reranker/consumer，替代 Spring 容器；`/health`、`/ready` 只返回组件布尔值，不泄露连接串与 token；内部鉴权用 `hmac.compare_digest` 常量时间比较。
容器基线：`rag-worker/Dockerfile`
```dockerfile
FROM python:3.12-slim
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin app
COPY requirements.txt ./
RUN pip install --no-cache-dir -i https://mirrors.aliyun.com/pypi/simple/ -r requirements.txt
COPY app ./app && USER 10001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```
- 先拷贝依赖清单再拷贝源码利用层缓存；非 root uid 10001；Compose 另加 `read_only`、`cap_drop`、内存限制；`HEALTHCHECK` 用标准库 `urllib` 请求 `/health`。

## 验收
```bash
cd deploy && docker compose -f compose.yaml up -d --build rag-worker
docker compose logs --tail 50 rag-worker
docker compose exec -T rag-worker python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
```
错误 token 调 `/internal/recall` 返回 401；正确 token 才进入业务；日志不含 DSN、密码或 API Key；能对照 `expert-team/app/main.py` 指出同样的 `BaseSettings(env_prefix="EXPERT_")`、`lifespan`、`/health` `/ready`。

## 面试讲解要点
没有 Spring 容器时如何保持工程化：显式构造的 `Worker`/`ToolCatalog` 做组合根，`lifespan` 管理启动与优雅停机，Pydantic Settings 统一配置，状态码 + 组件布尔值区分存活与就绪。容器侧强调非 root、只读根文件系统、最小依赖与内置 HEALTHCHECK——与 Java 镜像安全要求同构，只是命令从 JVM 换成 uvicorn。
