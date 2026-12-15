package com.smarttravel.conversation.domain;

import com.smarttravel.shared.api.PageResponse;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

public interface ConversationStore {

    ConversationRecord create(String userId, String title, List<String> modes,
                              String city, LocalDate startDate, LocalDate endDate);

    MessageRecord append(Long conversationId, String userId, String content, String thinking,
                         String role, List<String> modes, String toolCalls,
                         int totalTokens, String status);

    Optional<ConversationRecord> findOwned(Long conversationId, String userId);

    List<MessageRecord> recentMessages(Long conversationId, int limit);

    PageResponse<ConversationRecord> pageConversations(String userId, int page, int size);

    PageResponse<MessageRecord> pageMessages(Long conversationId, int page, int size);

    void softDelete(Long conversationId, String userId);

    void updateTitle(Long conversationId, String userId, String title);

    void updateGroup(Long conversationId, String userId, Long groupId);

    List<ConversationGroupRecord> listGroups(String userId);

    Optional<ConversationGroupRecord> findGroupOwned(Long groupId, String userId);

    Optional<ConversationGroupRecord> findGroupByName(String userId, String name);

    ConversationGroupRecord createGroup(String userId, String name);

    Optional<ConversationGroupRecord> renameGroup(Long groupId, String userId, String name);

    void clearGroupMembers(Long groupId, String userId);

    void deleteGroup(Long groupId, String userId);

    void finishAssistant(Long messageId, String userId, String content, String thinking,
                         String toolCalls, String citations, int totalTokens, String status);

    void recordUsage(String requestId, String userId, Long conversationId, String model,
                     int promptTokens, int completionTokens, int reasoningTokens,
                     int totalTokens, String source);
}
