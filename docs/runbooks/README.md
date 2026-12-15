# 运维 Runbook

| 场景 | 文档 |
|---|---|
| 首次部署 / 版本发布 | [deploy.md](deploy.md) |
| 发布异常回滚 | [rollback.md](rollback.md) |
| 登录密钥轮换 | [rotate-access-key.md](rotate-access-key.md) |
| MySQL 备份与恢复 | [backup-restore.md](backup-restore.md) |
| 多助手协作本地验收 | [expert-team-acceptance.md](expert-team-acceptance.md) |

通用约定：

- 所有命令在服务器 `smart-travel/deploy` 目录执行；
- `.env` 权限 600，任何密钥不进入仓库与镜像；
- 操作前先 `docker compose ps` 确认当前状态。
