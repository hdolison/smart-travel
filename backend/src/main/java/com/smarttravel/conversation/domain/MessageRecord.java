package com.smarttravel.conversation.domain;

import java.time.LocalDateTime;
import java.util.List;

public record MessageRecord(Long id, int seq, String role, String content, String thinking,
                            List<String> modes, String toolCalls, String citations, int totalTokens,
                            String status, LocalDateTime createdAt) {
}
