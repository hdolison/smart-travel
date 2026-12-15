package com.smarttravel.knowledge.domain;

import java.time.LocalDateTime;

public record KnowledgeEvent(String eventId, Long documentId, Long kbId, String userId,
                             String stage, String status, int attempt, String message,
                             String detail, String traceId, LocalDateTime occurredAt) {
}
