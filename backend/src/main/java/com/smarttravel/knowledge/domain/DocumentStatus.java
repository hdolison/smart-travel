package com.smarttravel.knowledge.domain;

import java.util.Set;

public enum DocumentStatus {
    UPLOADED,
    QUEUED,
    PARSING,
    CHUNKING,
    EMBEDDING,
    INDEXING,
    READY,
    FAILED,
    DELETING,
    DELETED;

    public boolean terminal() {
        return this == READY || this == FAILED || this == DELETED;
    }

    public boolean deletable() {
        return this == READY || this == FAILED || this == UPLOADED;
    }

    public static final Set<DocumentStatus> IN_PROGRESS = Set.of(
            QUEUED, PARSING, CHUNKING, EMBEDDING, INDEXING);
}
