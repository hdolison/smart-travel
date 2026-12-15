# 0002 Spring MVC + 虚拟线程 + SseEmitter，不用 WebFlux

## 决策

使用 Spring MVC、Java 21 虚拟线程与 `SseEmitter` 输出 SSE；MCP client 与 JDBC 保持阻塞模型。

## 原因

- MyBatis/JDBC 是阻塞的，混入 WebFlux 会引入线程池与事务边界问题。
- 虚拟线程让阻塞调用具备良好的并发能力，足以支撑演示规模。
- `SseEmitter` 与 Spring Security、ProblemDetail、虚拟线程配合简单。

## 代价

- 不能使用 WebFlux 的背压；通过工具预算、结果截断与 15s 心跳控制资源。
- 长连接数量受 Tomcat/虚拟线程与客户端限制。
