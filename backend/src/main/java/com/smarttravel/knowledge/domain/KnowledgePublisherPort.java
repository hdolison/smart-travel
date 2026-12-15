package com.smarttravel.knowledge.domain;

public interface KnowledgePublisherPort {

    void publishParse(KnowledgeDocument document, int attempt, String traceId);

    void publishDelete(KnowledgeDocument document, int attempt, String traceId);
}
