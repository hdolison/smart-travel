# Python 支线课堂：高级 Java 转 Python（9 章）

本支线面向熟悉 Java/Spring 的工程师，全部锚定仓库里真实可运行的两个 Python 服务：`rag-worker/`（知识库消费与召回）与 `expert-team/`（多助手协作后端 FastAPI + LangChain/LangGraph 侧车），重点覆盖 **Python 环境与启动、FastAPI、部署、LangChain/LangGraph**。

> 建议使用 Python 3.12 新建虚拟环境（`py -3.12 -m venv .venv`），不要复用仓库根目录可能存在的旧版本 `.venv`。Windows Git Bash 下运行测试统一用 `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe`。

## Java ↔ Python 概念对照

| Java / Spring | Python（本项目） | 对应代码 |
|---|---|---|
| Maven + `pom.xml` | venv + `requirements.txt` / `pyproject.toml` | `expert-team/requirements.txt`、`rag-worker/requirements.txt` |
| `java -jar app.jar` | `uvicorn app.main:app --port 8001` | `expert-team/Dockerfile`、`rag-worker/Dockerfile` |
| `@SpringBootApplication` + `@ConfigurationProperties` | FastAPI `lifespan` + `pydantic-settings` | `expert-team/app/main.py`、`app/config.py` |
| `record` + Bean Validation | Pydantic `BaseModel` + 字段别名/校验 | `expert-team/app/contracts.py` |
| `@RestController` + `@RequestMapping` | 路由装饰器 `@app.get/@app.post` | `expert-team/app/main.py` |
| `SseEmitter` / `StreamingResponse` | `StreamingResponse` + `asyncio.Queue` 异步生成器 | `expert-team/app/sse.py` |
| `RestClient` / `WebClient` | `httpx`（同步/异步客户端） | `expert-team/app/tools/chinatravel.py` |
| Spring AI `ChatClient` + `ToolCallback` | LangChain `ChatOpenAI` + `bind_tools`，LangGraph `StateGraph` | `expert-team/app/model.py`、`app/experts/runner.py`、`app/graph/` |
| JUnit + Mockito | `pytest` + 手写 Fake / `httpx.MockTransport` | `expert-team/tests/` |
| Logback + MDC | 标准库 `logging` + 脱敏工具 | `expert-team/app/tools/guards.py` |
| Spring Security 内部令牌校验 | `hmac.compare_digest` + Fail-Closed | `expert-team/app/auth.py` |

## 章节

| 章 | 主题 | 关键产出 / 验收 | 建议时机 |
|---|---|---|---|
| [01](01-env-and-startup.md) | 环境与启动：venv 取代 Maven，uvicorn 取代 `java -jar` | 新建 3.12 venv、隔离依赖、运行 pytest 与 `/health` | 实现前 |
| [02](02-rag-worker-tour.md) | 读懂可上线 Python 服务：rag-worker 导览 | `config.py`、`main.py` lifespan、HMAC、Dockerfile 非 root/HEALTHCHECK | 实现前 |
| [03](03-fastapi-vs-spring-mvc.md) | FastAPI 对照 Spring MVC：路由、校验、依赖、异常 | `expert-team` 路由/健康检查/内部 token 校验与 pytest | M1 |
| [04](04-asyncio-and-sse.md) | asyncio 与 SSE 流式：从 `SseEmitter` 到 `StreamingResponse` | `QueueSink`、事件帧、心跳、断连取消与日志 | M1 |
| [05](05-python-deployment.md) | Python 部署实战：Dockerfile、Compose 服务与本地排障 | 非 root/只读/健康检查/资源限制、`x-expert-env`、排障且不打印密钥 | M1–M2 |
| [06](06-langchain-basics.md) | LangChain 基础：ChatOpenAI 调 SiliconFlow、`bind_tools`、ReAct、usage | `ModelProvider`、单助手流式工具循环、usage 提取与累计去重 | M2–M3 |
| [07](07-mcp-and-subagents.md) | MCP 客户端与助手子 Agent：SSE / Streamable HTTP / Bearer | 三路 MCP 白名单、`ToolSpec`/`ToolRegistry`、预算/守卫/脱敏、六助手与 agent 标记 | M2–M3 |
| [08](08-langgraph-butler.md) | LangGraph 管家编排：StateGraph、条件边、逐个调度与汇总 | `plan_dispatch → run_expert → synthesize`、兜底计划、超时/取消/usage | M3 |
| [09](09-spring-integration-interview.md) | 接入 Spring Boot 与前端 + 面试串讲 | 模式互斥、内部协议映射、额度/取消、派活时间线与助手通道、验收与双实现对比 | M4–M5 |

## 本地验收命令

```bash
cd expert-team
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt -r requirements-dev.txt
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q     # 56 passed

cd ../deploy
docker compose --env-file .env -f compose.yaml -f compose.dev.yaml up -d --build --no-deps --force-recreate expert-team
docker compose --env-file .env exec -T expert-team python -c \
  "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8001/health').read().decode())"
```

完整本地验收记录见 [docs/runbooks/expert-team-acceptance.md](../runbooks/expert-team-acceptance.md)，架构决策见 [docs/adr/0008-expert-team-langchain.md](../adr/0008-expert-team-langchain.md)。
