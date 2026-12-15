package com.smarttravel.conversation.application;

import com.smarttravel.conversation.domain.ConversationGroupRecord;
import com.smarttravel.conversation.domain.ConversationRecord;
import com.smarttravel.conversation.domain.ConversationStore;
import com.smarttravel.conversation.domain.MessageRecord;
import com.smarttravel.shared.api.PageResponse;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.util.List;

@Service
public class ConversationService {

    private static final int MAX_GROUP_NAME_LENGTH = 30;
    private static final int MAX_TITLE_LENGTH = 60;

    private final ConversationStore store;

    public ConversationService(ConversationStore store) {
        this.store = store;
    }

    public ConversationRecord create(String userId, String title, List<String> modes,
                                     String city, LocalDate startDate, LocalDate endDate) {
        return store.create(userId, title, modes, city, startDate, endDate);
    }

    public MessageRecord append(String userId, Long conversationId, String content, String thinking,
                                String role, List<String> modes, String toolCalls,
                                int totalTokens, String status) {
        return store.append(conversationId, userId, content, thinking, role, modes, toolCalls,
                totalTokens, status);
    }

    public MessageRecord startAssistant(String userId, Long conversationId, List<String> modes) {
        return append(userId, conversationId, "", null, "assistant", modes, null, 0, "STREAMING");
    }

    public void finishAssistant(String userId, Long messageId, String content, String thinking,
                                String toolCalls, String citations, int totalTokens, String status) {
        store.finishAssistant(messageId, userId, content, thinking, toolCalls, citations,
                totalTokens, status);
    }

    public ConversationRecord requireOwned(Long conversationId, String userId) {
        return store.findOwned(conversationId, userId)
                .orElseThrow(() -> new DomainException(ErrorCode.NOT_FOUND, "会话不存在"));
    }

    public List<MessageRecord> recentMessages(Long conversationId, String userId, int limit) {
        requireOwned(conversationId, userId);
        return store.recentMessages(conversationId, Math.max(1, Math.min(limit, 100)));
    }

    public PageResponse<ConversationRecord> list(String userId, int page, int size) {
        return store.pageConversations(userId, Math.max(1, page), Math.max(1, Math.min(size, 100)));
    }

    public PageResponse<MessageRecord> messages(Long conversationId, String userId, int page, int size) {
        requireOwned(conversationId, userId);
        return store.pageMessages(conversationId, Math.max(1, page), Math.max(1, Math.min(size, 100)));
    }

    public void delete(Long conversationId, String userId) {
        requireOwned(conversationId, userId);
        store.softDelete(conversationId, userId);
    }

    public ConversationRecord renameConversation(Long conversationId, String userId, String title) {
        requireOwned(conversationId, userId);
        String normalized = normalizeName(title, MAX_TITLE_LENGTH, "对话名称");
        store.updateTitle(conversationId, userId, normalized);
        return requireOwned(conversationId, userId);
    }

    public ConversationRecord moveConversation(Long conversationId, String userId, Long groupId) {
        requireOwned(conversationId, userId);
        if (groupId != null) {
            requireOwnedGroup(groupId, userId);
        }
        store.updateGroup(conversationId, userId, groupId);
        return requireOwned(conversationId, userId);
    }

    public List<ConversationGroupRecord> listGroups(String userId) {
        return store.listGroups(userId);
    }

    public ConversationGroupRecord createGroup(String userId, String name) {
        String normalized = normalizeName(name, MAX_GROUP_NAME_LENGTH, "分组名称");
        store.findGroupByName(userId, normalized).ifPresent(existing -> {
            throw new DomainException(ErrorCode.CONFLICT, "分组名称已存在");
        });
        return store.createGroup(userId, normalized);
    }

    public ConversationGroupRecord renameGroup(Long groupId, String userId, String name) {
        ConversationGroupRecord existing = requireOwnedGroup(groupId, userId);
        String normalized = normalizeName(name, MAX_GROUP_NAME_LENGTH, "分组名称");
        store.findGroupByName(userId, normalized)
                .filter(found -> !found.id().equals(existing.id()))
                .ifPresent(found -> {
                    throw new DomainException(ErrorCode.CONFLICT, "分组名称已存在");
                });
        return store.renameGroup(groupId, userId, normalized)
                .orElseThrow(() -> new DomainException(ErrorCode.NOT_FOUND, "分组不存在"));
    }

    @Transactional
    public void deleteGroup(Long groupId, String userId) {
        requireOwnedGroup(groupId, userId);
        store.clearGroupMembers(groupId, userId);
        store.deleteGroup(groupId, userId);
    }

    private ConversationGroupRecord requireOwnedGroup(Long groupId, String userId) {
        return store.findGroupOwned(groupId, userId)
                .orElseThrow(() -> new DomainException(ErrorCode.NOT_FOUND, "分组不存在"));
    }

    private static String normalizeName(String raw, int maxLength, String label) {
        if (raw == null) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR, label + "不能为空");
        }
        String value = raw.strip();
        if (value.isEmpty()) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR, label + "不能为空");
        }
        if (value.length() > maxLength) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR, label + "最多" + maxLength + "个字符");
        }
        return value;
    }

    public void recordUsage(String requestId, String userId, Long conversationId, String model,
                            int promptTokens, int completionTokens, int reasoningTokens,
                            int totalTokens, String source) {
        store.recordUsage(requestId, userId, conversationId, model, promptTokens, completionTokens,
                reasoningTokens, totalTokens, source);
    }
}
