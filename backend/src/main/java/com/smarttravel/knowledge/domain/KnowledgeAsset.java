package com.smarttravel.knowledge.domain;

public record KnowledgeAsset(Long id, Long documentId, Long kbId, String userId,
                             String objectKey, String figureRef, Integer pageNo,
                             String mimeType, int width, int height, long fileSize,
                             String caption) {
}
