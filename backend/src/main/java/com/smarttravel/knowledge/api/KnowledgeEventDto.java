package com.smarttravel.knowledge.api;

import com.smarttravel.knowledge.domain.KnowledgeEvent;

import java.time.LocalDateTime;

public record KnowledgeEventDto(String eventId, Long documentId, String fileName, String userId,
                                String stage, String status, int attempt, String message,
                                String traceId, LocalDateTime occurredAt) {

    public static KnowledgeEventDto from(KnowledgeEvent event, String fileName) {
        return new KnowledgeEventDto(event.eventId(), event.documentId(), fileName, event.userId(),
                event.stage(), event.status(), event.attempt(), event.message(),
                event.traceId(), event.occurredAt());
    }
}
