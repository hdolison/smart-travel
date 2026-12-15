#!/usr/bin/env sh
set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT_DIR"

read_dotenv() {
    key="$1"
    [ -f .env ] || return 0
    sed -n "s/^[[:space:]]*${key}=//p" .env | tail -n 1 | tr -d '\r'
}

BACKEND_UID=${BACKEND_UID:-$(read_dotenv BACKEND_UID)}
BACKEND_GID=${BACKEND_GID:-$(read_dotenv BACKEND_GID)}
BACKEND_UID=${BACKEND_UID:-1000}
BACKEND_GID=${BACKEND_GID:-1000}

mkdir -p \
    app \
    data/mysql data/redis data/nacos data/postgres data/rabbitmq data/rustfs \
    logs/backend logs/mysql logs/redis logs/nacos logs/nginx logs/rabbitmq logs/rustfs

# Official image runtime users:
#   mysql / redis / postgres: 999:999
#   rabbitmq (alpine): 100:101
#   nginx-unprivileged: 101:101
#   rustfs: 10001:10001
#   backend (compose user): BACKEND_UID/BACKEND_GID or 1000:1000
# Nacos currently runs as root in the official image; 1000 is harmless if it changes.
chown -R 999:999 data/mysql logs/mysql 2>/dev/null || true
chown -R 999:999 data/redis logs/redis 2>/dev/null || true
chown -R 999:999 data/postgres 2>/dev/null || true
chown -R 100:101 data/rabbitmq logs/rabbitmq 2>/dev/null || true
chown -R 10001:10001 data/rustfs logs/rustfs 2>/dev/null || true
chown -R 101:101 logs/nginx 2>/dev/null || true
chown -R "${BACKEND_UID:-1000}:${BACKEND_GID:-1000}" logs/backend 2>/dev/null || true
chown -R 1000:1000 data/nacos logs/nacos 2>/dev/null || true

chmod 750 \
    data/mysql data/redis data/nacos data/postgres data/rabbitmq data/rustfs \
    logs/backend logs/mysql logs/redis logs/nacos logs/nginx logs/rabbitmq logs/rustfs 2>/dev/null || true

# MySQL rejects world-writable config files; keep host configs read-only for the service user
chmod 644 config/mysql/my.cnf config/redis/redis.conf config/redis/start.sh 2>/dev/null || true

echo "prepared host bind directories under $ROOT_DIR"
