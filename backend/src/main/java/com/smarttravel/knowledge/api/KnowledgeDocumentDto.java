package com.smarttravel.knowledge.api;

import com.smarttravel.knowledge.domain.KnowledgeDocument;

import java.time.LocalDateTime;

public record KnowledgeDocumentDto(Long id, Long kbId, String fileName, String fileExt,
                                   String mimeType, long fileSize, String status,
                                   String errorCode, String errorMessage, int retryCount,
                                   int pageCount, int chunkCount, int imageCount,
                                   LocalDateTime queuedAt, LocalDateTime readyAt,
                                   LocalDateTime createdAt, LocalDateTime updatedAt) {

    public static KnowledgeDocumentDto from(KnowledgeDocument document) {
        return new KnowledgeDocumentDto(document.id(), document.kbId(), document.fileName(),
                document.fileExt(), document.mimeType(), document.fileSize(),
                document.status().name(), document.errorCode(), document.errorMessage(),
                document.retryCount(), document.pageCount(), document.chunkCount(),
                document.imageCount(), document.queuedAt(), document.readyAt(),
                document.createdAt(), document.updatedAt());
    }
}
