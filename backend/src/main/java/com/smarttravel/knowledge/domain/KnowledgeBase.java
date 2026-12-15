package com.smarttravel.knowledge.domain;

import java.time.LocalDateTime;

public record KnowledgeBase(Long id, String userId, String name, String status,
                            LocalDateTime createdAt, LocalDateTime updatedAt) {
}
