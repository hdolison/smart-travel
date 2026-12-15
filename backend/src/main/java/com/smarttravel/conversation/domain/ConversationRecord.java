package com.smarttravel.conversation.domain;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

public record ConversationRecord(Long id, String userId, String title, List<String> modes,
                                 String city, LocalDate startDate, LocalDate endDate,
                                 Long groupId, LocalDateTime updatedAt) {

    public ConversationRecord(Long id, String userId, String title, List<String> modes,
                              String city, LocalDate startDate, LocalDate endDate,
                              LocalDateTime updatedAt) {
        this(id, userId, title, modes, city, startDate, endDate, null, updatedAt);
    }
}
