package com.smarttravel.knowledge.api;

public record KnowledgeBaseView(Long id, String name, int documentCount,
                                int maxDocuments, long maxFileBytes,
                                long usedBytes, long maxTotalBytes, boolean unlimited) {
}
