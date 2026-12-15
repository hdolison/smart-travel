#!/bin/sh
set -eu

HOST="${NACOS_HOST:-nacos:8848}"
DATA_ID="${NACOS_DATA_ID:-smart-travel.yaml}"
GROUP="${NACOS_GROUP:-DEFAULT_GROUP}"
FILE="${1:-/config/smart-travel.yaml}"

for attempt in $(seq 1 30); do
  code=$(curl -s -o /tmp/nacos-init.out -w '%{http_code}' \
    -X POST "http://${HOST}/nacos/v1/cs/configs" \
    --data-urlencode "dataId=${DATA_ID}" \
    --data-urlencode "group=${GROUP}" \
    --data-urlencode "type=yaml" \
    --data-urlencode "content@${FILE}" || true)
  if [ "$code" = "200" ]; then
    echo "Nacos config ${DATA_ID} published"
    exit 0
  fi
  echo "Nacos init attempt ${attempt} failed (HTTP ${code}); retrying..."
  sleep 2
done

echo "Failed to publish Nacos config; import ${FILE} manually in the console." >&2
exit 1
