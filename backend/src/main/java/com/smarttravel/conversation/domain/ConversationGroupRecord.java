package com.smarttravel.conversation.domain;

import java.time.LocalDateTime;

public record ConversationGroupRecord(Long id, String userId, String name, LocalDateTime createdAt) {
}
