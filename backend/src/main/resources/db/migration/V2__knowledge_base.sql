ALTER TABLE chat_message ADD COLUMN citations JSON NULL AFTER tool_calls;

CREATE TABLE knowledge_base (
    id BIGINT NOT NULL AUTO_INCREMENT,
    user_id VARCHAR(64) NOT NULL,
    name VARCHAR(100) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',
    created_at DATETIME(3) NOT NULL,
    updated_at DATETIME(3) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_knowledge_base_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE knowledge_document (
    id BIGINT NOT NULL AUTO_INCREMENT,
    kb_id BIGINT NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    file_ext VARCHAR(16) NOT NULL,
    mime_type VARCHAR(128) NOT NULL,
    file_size BIGINT NOT NULL,
    content_sha256 CHAR(64) NOT NULL,
    source_object_key VARCHAR(512) NULL,
    status VARCHAR(24) NOT NULL,
    error_code VARCHAR(64) NULL,
    error_message VARCHAR(500) NULL,
    retry_count INT NOT NULL DEFAULT 0,
    page_count INT NOT NULL DEFAULT 0,
    chunk_count INT NOT NULL DEFAULT 0,
    image_count INT NOT NULL DEFAULT 0,
    queued_at DATETIME(3) NULL,
    ready_at DATETIME(3) NULL,
    deleted_at DATETIME(3) NULL,
    created_at DATETIME(3) NOT NULL,
    updated_at DATETIME(3) NOT NULL,
    deleted TINYINT NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    KEY idx_knowledge_doc_kb_time (kb_id, created_at),
    KEY idx_knowledge_doc_user_status (user_id, status, created_at),
    KEY idx_knowledge_doc_sha (kb_id, content_sha256)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE knowledge_upload_event (
    id BIGINT NOT NULL AUTO_INCREMENT,
    event_id VARCHAR(100) NOT NULL,
    document_id BIGINT NOT NULL,
    kb_id BIGINT NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    stage VARCHAR(32) NOT NULL,
    status VARCHAR(24) NOT NULL,
    attempt INT NOT NULL DEFAULT 0,
    message VARCHAR(500) NULL,
    detail JSON NULL,
    trace_id VARCHAR(64) NULL,
    occurred_at DATETIME(3) NOT NULL,
    created_at DATETIME(3) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_knowledge_event_id (event_id),
    KEY idx_knowledge_event_doc_time (document_id, occurred_at),
    KEY idx_knowledge_event_user_time (user_id, occurred_at),
    KEY idx_knowledge_event_time (occurred_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE knowledge_image_asset (
    id BIGINT NOT NULL AUTO_INCREMENT,
    document_id BIGINT NOT NULL,
    kb_id BIGINT NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    object_key VARCHAR(512) NOT NULL,
    figure_ref VARCHAR(32) NULL,
    page_no INT NULL,
    mime_type VARCHAR(64) NOT NULL,
    width INT NOT NULL DEFAULT 0,
    height INT NOT NULL DEFAULT 0,
    file_size BIGINT NOT NULL DEFAULT 0,
    caption VARCHAR(1000) NULL,
    created_at DATETIME(3) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uk_knowledge_asset_key (document_id, object_key),
    KEY idx_knowledge_asset_user (user_id),
    KEY idx_knowledge_asset_doc (document_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
