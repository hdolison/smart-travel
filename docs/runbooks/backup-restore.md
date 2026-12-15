# Runbook：MySQL 备份与恢复

## 每日备份（cron）

```bash
# /etc/cron.d/smart-travel-backup
0 3 * * * root cd /opt/smart-travel/deploy && \
  docker compose exec -T mysql mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" \
    --single-transaction --routines --triggers smart_travel \
  | gzip > /opt/backups/smart_travel-$(date +\%F).sql.gz
0 4 * * * root find /opt/backups -name '*.sql.gz' -mtime +7 -delete
```

`MYSQL_ROOT_PASSWORD` 从 `.env` 注入；备份目录权限 600。

## 恢复

```bash
gunzip -c /opt/backups/smart_travel-2026-12-12.sql.gz | \
  docker compose exec -T mysql mysql -uroot -p"$MYSQL_ROOT_PASSWORD" smart_travel
```

恢复后验证：

```bash
docker compose exec mysql mysql -uroot -p"$MYSQL_ROOT_PASSWORD" smart_travel \
  -e "select count(*) from conversation; select count(*) from chat_message;"
```

## Redis

- 已启用 AOF（`--appendonly yes`），数据卷 `redis-data` 持久化；
- 额度计数以 MySQL `token_usage` 为对账依据，必要时可重算；
- 每周对 `mysql-data / redis-data / nacos-data` 卷做快照（云硬盘快照或 `docker run --volumes-from` 打包）。

## 演练要求

上线前至少做一次恢复演练：备份 → 在测试库恢复 → 启动后端 → 登录查看历史。
