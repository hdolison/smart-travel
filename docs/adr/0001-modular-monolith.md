# 0001 模块化单体而非微服务

## 决策

单 Maven 模块、按功能分包（auth/quota/conversation/chat），每个功能内部 `api → application → domain ← infrastructure`。ArchUnit 强制依赖方向。

## 原因

- 单台 CVM + Docker Compose 的部署目标。
- 端口/适配器已经隔离外部系统（MySQL、Redis、Spring AI、MCP、Nacos），未来需要独立发布时可按功能拆出。
- 避免为面试项目引入注册中心、分布式事务与多仓库构建成本。

## 代价

- 不能按服务独立扩缩容；以垂直扩容为主。
- 需要 ArchUnit 持续守住边界，否则容易退化为分层不清的单体。
