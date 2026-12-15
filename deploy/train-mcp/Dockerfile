FROM node:22-alpine

RUN apk add --no-cache ca-certificates \
    && npm install -g 12306-mcp@0.3.10 \
        --registry=https://registry.npmmirror.com \
        --no-audit --no-fund

USER node
EXPOSE 8080
ENTRYPOINT ["12306-mcp", "--host", "0.0.0.0", "--port", "8080"]
