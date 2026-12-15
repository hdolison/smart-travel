package com.smarttravel.knowledge.domain;

import java.time.LocalDateTime;

public record KnowledgeDocument(Long id, Long kbId, String userId, String fileName,
                                String fileExt, String mimeType, long fileSize,
                                String contentSha256, String sourceObjectKey,
                                DocumentStatus status, String errorCode, String errorMessage,
                                int retryCount, int pageCount, int chunkCount, int imageCount,
                                LocalDateTime queuedAt, LocalDateTime readyAt,
                                LocalDateTime createdAt, LocalDateTime updatedAt) {
}
