FROM paradedb/paradedb:0.28.0

USER root

# ParadeDB provides pg_search; install the pgvector extension as well so the
# worker can maintain both HNSW and BM25 indexes in the same database.
RUN set -eux; \
    PG_MAJOR="$(pg_config --version | awk '{print $2}' | cut -d. -f1)"; \
    if [ ! -f "/usr/share/postgresql/${PG_MAJOR}/extension/vector.control" ]; then \
        sed -i 's|deb.debian.org|mirrors.aliyun.com|g; s|security.debian.org|mirrors.aliyun.com|g' \
            /etc/apt/sources.list /etc/apt/sources.list.d/* 2>/dev/null || true; \
        apt-get update; \
        apt-get install -y --no-install-recommends "postgresql-${PG_MAJOR}-pgvector"; \
        rm -rf /var/lib/apt/lists/*; \
    fi; \
    test -f "/usr/share/postgresql/${PG_MAJOR}/extension/vector.control"; \
    test -f "/usr/share/postgresql/${PG_MAJOR}/extension/pg_search.control"

USER postgres
