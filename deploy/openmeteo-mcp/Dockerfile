FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN pip install -i https://mirrors.aliyun.com/pypi/simple/ --no-cache-dir mcp-proxy==0.15.2

ARG OPENMETEO_MCP_URL=https://github.com/gbrigandi/mcp-server-openmeteo/releases/download/v0.1.0/mcp-server-openmeteo-linux-amd64
ADD ${OPENMETEO_MCP_URL} /usr/local/bin/mcp-server-openmeteo

RUN chmod 755 /usr/local/bin/mcp-server-openmeteo \
    && useradd --create-home --shell /usr/sbin/nologin app

USER app

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

CMD ["mcp-proxy", "--host", "0.0.0.0", "--port", "8000", \
     "--allowed-host", "openmeteo-mcp:8000", \
     "--allowed-host", "127.0.0.1:8000", \
     "--allowed-host", "localhost:8000", \
     "--", "/usr/local/bin/mcp-server-openmeteo"]
