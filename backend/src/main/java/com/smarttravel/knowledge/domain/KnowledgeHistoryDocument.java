package com.smarttravel.knowledge.domain;

import java.time.LocalDateTime;

public record KnowledgeHistoryDocument(Long documentId, String fileName, String userId,
                                       String latestStage, String latestStatus,
                                       LocalDateTime latestAt, int eventCount) {
}
