package com.smarttravel.conversation.api;

import java.time.LocalDateTime;

public record ConversationGroupDto(Long id, String name, LocalDateTime createdAt) {
}
