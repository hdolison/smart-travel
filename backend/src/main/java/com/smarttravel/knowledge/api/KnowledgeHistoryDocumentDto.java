package com.smarttravel.knowledge.api;

import com.smarttravel.knowledge.domain.KnowledgeHistoryDocument;

import java.time.LocalDateTime;

public record KnowledgeHistoryDocumentDto(Long documentId, String fileName, String userId,
                                          String latestStage, String latestStatus,
                                          LocalDateTime latestAt, int eventCount) {

    public static KnowledgeHistoryDocumentDto from(KnowledgeHistoryDocument document) {
        return new KnowledgeHistoryDocumentDto(document.documentId(), document.fileName(),
                document.userId(), document.latestStage(), document.latestStatus(),
                document.latestAt(), document.eventCount());
    }
}
