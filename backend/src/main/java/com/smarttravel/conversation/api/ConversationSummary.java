package com.smarttravel.conversation.api;

import java.time.LocalDateTime;
import java.util.List;

public record ConversationSummary(Long id, String title, List<String> modes, Long groupId,
                                  LocalDateTime updatedAt) {
}
