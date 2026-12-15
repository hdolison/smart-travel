# 第 1 章 环境与启动：venv 取代 Maven，uvicorn 取代 `java -jar`

## 目标

把 Python 项目跑起来并理解与 Java 的差异：没有全局 `~/.m2`，每个项目用独立虚拟环境隔离解释器与依赖；没有 fat jar，Web 服务通过 `uvicorn` 加载 `app.main:app` 这个 ASGI 应用对象启动。

## 关键代码 / 命令

仓库两个可运行服务结构一致：

```text
expert-team/  requirements.txt  requirements-dev.txt  pyproject.toml  app/main.py  tests/
rag-worker/   requirements.txt  requirements-dev.txt  pyproject.toml  app/main.py  tests/
```

Windows Git Bash 下创建 3.12 虚拟环境并安装依赖：

```bash
cd expert-team
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -i https://mirrors.aliyun.com/pypi/simple/ \
  -r requirements.txt -r requirements-dev.txt
.venv/Scripts/python.exe --version                 # Python 3.12.x
```

运行测试与启动服务：

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q     # 55 passed
EXPERT_INTERNAL_TOKEN=dev .venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
curl -s http://127.0.0.1:8001/health
```

容器内启动命令相同，只是工作目录固定 `/app` 且监听 `0.0.0.0`：

```dockerfile
# expert-team/Dockerfile
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
```

## 与 Java 的对应关系

- `pom.xml` 依赖解析 ≈ `pip install -r requirements.txt`；`venv` ≈ 项目级 JDK + 本地仓库。
- `mvn test` ≈ `python -m pytest`；pytest 自动发现 `test_*` 函数，无需启动容器。
- `java -jar target/app.jar` ≈ `uvicorn app.main:app --port 8001`：`app.main` 是模块路径，`app` 是模块内 FastAPI 实例。
- `requirements-dev.txt` 只装 pytest，生产镜像仅复制 `requirements.txt`，不把测试依赖带进镜像。

## 验收

1. `.venv/Scripts/python.exe --version` 为 3.12.x，不是复用仓库旧版本 `.venv`。
2. `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q` 输出 55 passed。
3. 本地启动 uvicorn 后 `curl /health` 返回组件 JSON；未配置模型 503，配置后 200。
4. 能解释为何用版本区间 `>=x,<y` 且不使用全局 `pip install`。

## 面试讲解要点

强调“环境确定性”：Java 有 JDK 版本与 Maven 锁，Python 用 venv + 版本区间 + 基础镜像 `python:3.12-slim` 保证一致；启动入口只有 `app.main:app`，配置全部来自环境变量前缀（`EXPERT_` / `RAG_`），同一镜像可在本地 Compose、CI 与生产直接运行，无需重新打包业务配置。
