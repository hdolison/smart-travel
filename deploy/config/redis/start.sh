#!/bin/sh
set -eu

if [ -n "${REDIS_PASSWORD:-}" ]; then
    exec redis-server /usr/local/etc/redis/redis.conf --requirepass "$REDIS_PASSWORD"
fi

exec redis-server /usr/local/etc/redis/redis.conf
