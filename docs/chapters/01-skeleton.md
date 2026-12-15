# 第 1 章 工程骨架与分层

## 目标

单 Maven 模块的模块化单体：`auth / quota / conversation / chat` 每个功能内部固定 `api → application → domain`，`infrastructure` 实现 `domain` 端口；依赖方向由 ArchUnit 强制。

## 关键结构

```
com.smarttravel
├─ config/          组合根：SecurityConfig、AppProperties、McpConfig…
├─ shared/          ProblemDetail、JWT 过滤器、异常体系
├─ auth|quota|conversation|chat/
│   ├─ api/         Controller、DTO、SSE 出口
│   ├─ application/ 用例编排、事务、ModeRouter、ThinkingStreamSplitter
│   ├─ domain/      记录/枚举/端口（不依赖 Spring）
│   └─ infrastructure/ MyBatis、Redis、Spring AI、MCP、HTTP 适配器
```

## 原理

- **为什么单模块**：只有一个可部署单元，拆 Maven 模块只增加构建成本；边界靠 ArchUnit 而不是物理隔离。
- **端口/适配器**：application 依赖 `ChatModelPort`、`ToolCatalogPort`、`QuotaStore` 等端口，外部系统变化不影响用例。
- **领域不依赖框架**：`domain` 层没有任何 Spring/MyBatis/Redis 注解，方便纯单测。

## 动手

```bash
cd backend
mvn test          # 含 ArchitectureTest（ArchUnit）与领域单测
```

Flyway 迁移在 `src/main/resources/db/migration/V1__init.sql`：`conversation / chat_message / token_usage / user_account` 四张表。

## 验收

- `mvn test` 绿色，ArchUnit 无违规；
- 启动后 `GET /actuator/health` 返回 `{"status":"UP"}`；
- MySQL 中四张表存在。

## 面试讲解要点

讲清“为什么模块化单体而不是微服务”：单团队、单发布单元，先保证边界清晰，未来按独立发布边界再拆。
