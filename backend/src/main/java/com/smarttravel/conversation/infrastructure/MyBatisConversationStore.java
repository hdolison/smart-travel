package com.smarttravel.conversation.infrastructure;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.smarttravel.conversation.domain.ConversationGroupRecord;
import com.smarttravel.conversation.domain.ConversationRecord;
import com.smarttravel.conversation.domain.ConversationStore;
import com.smarttravel.conversation.domain.MessageRecord;
import com.smarttravel.shared.api.PageResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Optional;

@Component
public class MyBatisConversationStore implements ConversationStore {

    private static final Logger log = LoggerFactory.getLogger(MyBatisConversationStore.class);

    private final ConversationMapper conversationMapper;
    private final ChatMessageMapper chatMessageMapper;
    private final TokenUsageMapper tokenUsageMapper;
    private final ConversationGroupMapper groupMapper;

    public MyBatisConversationStore(ConversationMapper conversationMapper,
                                    ChatMessageMapper chatMessageMapper,
                                    TokenUsageMapper tokenUsageMapper,
                                    ConversationGroupMapper groupMapper) {
        this.conversationMapper = conversationMapper;
        this.chatMessageMapper = chatMessageMapper;
        this.tokenUsageMapper = tokenUsageMapper;
        this.groupMapper = groupMapper;
    }

    @Override
    public ConversationRecord create(String userId, String title, List<String> modes,
                                     String city, LocalDate startDate, LocalDate endDate) {
        LocalDateTime now = LocalDateTime.now();
        ConversationEntity entity = new ConversationEntity();
        entity.setUserId(userId);
        entity.setTitle(truncate(title, 200));
        entity.setModes(String.join(",", modes));
        entity.setCity(city);
        entity.setStartDate(startDate);
        entity.setEndDate(endDate);
        entity.setStatus("ACTIVE");
        entity.setCreatedAt(now);
        entity.setUpdatedAt(now);
        entity.setDeleted(0);
        conversationMapper.insert(entity);
        return toRecord(entity);
    }

    @Override
    public MessageRecord append(Long conversationId, String userId, String content, String thinking,
                                String role, List<String> modes, String toolCalls,
                                int totalTokens, String status) {
        LocalDateTime now = LocalDateTime.now();
        ChatMessageEntity entity = new ChatMessageEntity();
        entity.setConversationId(conversationId);
        entity.setUserId(userId);
        entity.setSeq(conversationMapper.nextSeq(conversationId));
        entity.setRole(role);
        entity.setContent(content == null ? "" : content);
        entity.setThinking(thinking);
        entity.setModes(modes == null ? null : String.join(",", modes));
        entity.setToolCalls(toolCalls);
        entity.setTotalTokens(totalTokens);
        entity.setStatus(status);
        entity.setCreatedAt(now);
        chatMessageMapper.insert(entity);
        touch(conversationId, modes, now);
        return toRecord(entity);
    }

    @Override
    public Optional<ConversationRecord> findOwned(Long conversationId, String userId) {
        ConversationEntity entity = conversationMapper.selectById(conversationId);
        if (entity == null || (entity.getDeleted() != null && entity.getDeleted() == 1)
                || !userId.equals(entity.getUserId())) {
            return Optional.empty();
        }
        return Optional.of(toRecord(entity));
    }

    @Override
    public List<MessageRecord> recentMessages(Long conversationId, int limit) {
        List<ChatMessageEntity> descending = chatMessageMapper.selectList(
                new LambdaQueryWrapper<ChatMessageEntity>()
                        .eq(ChatMessageEntity::getConversationId, conversationId)
                        .orderByDesc(ChatMessageEntity::getSeq)
                        .last("LIMIT " + Math.max(1, Math.min(limit, 100))));
        Collections.reverse(descending);
        return descending.stream().map(MyBatisConversationStore::toRecord).toList();
    }

    @Override
    public PageResponse<ConversationRecord> pageConversations(String userId, int page, int size) {
        Page<ConversationEntity> result = conversationMapper.selectPage(new Page<>(page, size),
                new LambdaQueryWrapper<ConversationEntity>()
                        .eq(ConversationEntity::getUserId, userId)
                        .eq(ConversationEntity::getDeleted, 0)
                        .orderByDesc(ConversationEntity::getUpdatedAt));
        return PageResponse.of((int) result.getCurrent(), (int) result.getSize(), result.getTotal(),
                result.getRecords().stream().map(MyBatisConversationStore::toRecord).toList());
    }

    @Override
    public PageResponse<MessageRecord> pageMessages(Long conversationId, int page, int size) {
        Page<ChatMessageEntity> result = chatMessageMapper.selectPage(new Page<>(page, size),
                new LambdaQueryWrapper<ChatMessageEntity>()
                        .eq(ChatMessageEntity::getConversationId, conversationId)
                        .orderByAsc(ChatMessageEntity::getSeq));
        return PageResponse.of((int) result.getCurrent(), (int) result.getSize(), result.getTotal(),
                result.getRecords().stream().map(MyBatisConversationStore::toRecord).toList());
    }

    @Override
    public void softDelete(Long conversationId, String userId) {
        conversationMapper.delete(new LambdaQueryWrapper<ConversationEntity>()
                .eq(ConversationEntity::getId, conversationId)
                .eq(ConversationEntity::getUserId, userId));
    }

    @Override
    public void updateTitle(Long conversationId, String userId, String title) {
        conversationMapper.update(null, new LambdaUpdateWrapper<ConversationEntity>()
                .eq(ConversationEntity::getId, conversationId)
                .eq(ConversationEntity::getUserId, userId)
                .eq(ConversationEntity::getDeleted, 0)
                .set(ConversationEntity::getTitle, title));
    }

    @Override
    public void updateGroup(Long conversationId, String userId, Long groupId) {
        conversationMapper.update(null, new LambdaUpdateWrapper<ConversationEntity>()
                .eq(ConversationEntity::getId, conversationId)
                .eq(ConversationEntity::getUserId, userId)
                .eq(ConversationEntity::getDeleted, 0)
                .set(ConversationEntity::getGroupId, groupId));
    }

    @Override
    public List<ConversationGroupRecord> listGroups(String userId) {
        return groupMapper.selectList(new LambdaQueryWrapper<ConversationGroupEntity>()
                        .eq(ConversationGroupEntity::getUserId, userId)
                        .eq(ConversationGroupEntity::getDeleted, 0)
                        .orderByAsc(ConversationGroupEntity::getCreatedAt)
                        .orderByAsc(ConversationGroupEntity::getId))
                .stream()
                .map(MyBatisConversationStore::toRecord)
                .toList();
    }

    @Override
    public Optional<ConversationGroupRecord> findGroupOwned(Long groupId, String userId) {
        if (groupId == null) {
            return Optional.empty();
        }
        ConversationGroupEntity entity = groupMapper.selectById(groupId);
        if (entity == null || (entity.getDeleted() != null && entity.getDeleted() == 1)
                || !userId.equals(entity.getUserId())) {
            return Optional.empty();
        }
        return Optional.of(toRecord(entity));
    }

    @Override
    public Optional<ConversationGroupRecord> findGroupByName(String userId, String name) {
        List<ConversationGroupEntity> rows = groupMapper.selectList(
                new LambdaQueryWrapper<ConversationGroupEntity>()
                        .eq(ConversationGroupEntity::getUserId, userId)
                        .eq(ConversationGroupEntity::getName, name)
                        .eq(ConversationGroupEntity::getDeleted, 0)
                        .last("LIMIT 1"));
        return rows.stream().findFirst().map(MyBatisConversationStore::toRecord);
    }

    @Override
    public ConversationGroupRecord createGroup(String userId, String name) {
        LocalDateTime now = LocalDateTime.now();
        ConversationGroupEntity entity = new ConversationGroupEntity();
        entity.setUserId(userId);
        entity.setName(name);
        entity.setCreatedAt(now);
        entity.setUpdatedAt(now);
        entity.setDeleted(0);
        groupMapper.insert(entity);
        return toRecord(entity);
    }

    @Override
    public Optional<ConversationGroupRecord> renameGroup(Long groupId, String userId, String name) {
        ConversationGroupEntity entity = groupMapper.selectById(groupId);
        if (entity == null || (entity.getDeleted() != null && entity.getDeleted() == 1)
                || !userId.equals(entity.getUserId())) {
            return Optional.empty();
        }
        entity.setName(name);
        entity.setUpdatedAt(LocalDateTime.now());
        groupMapper.updateById(entity);
        return Optional.of(toRecord(entity));
    }

    @Override
    public void clearGroupMembers(Long groupId, String userId) {
        conversationMapper.update(null, new LambdaUpdateWrapper<ConversationEntity>()
                .eq(ConversationEntity::getUserId, userId)
                .eq(ConversationEntity::getGroupId, groupId)
                .eq(ConversationEntity::getDeleted, 0)
                .set(ConversationEntity::getGroupId, null));
    }

    @Override
    public void deleteGroup(Long groupId, String userId) {
        groupMapper.delete(new LambdaQueryWrapper<ConversationGroupEntity>()
                .eq(ConversationGroupEntity::getId, groupId)
                .eq(ConversationGroupEntity::getUserId, userId));
    }

    @Override
    public void finishAssistant(Long messageId, String userId, String content, String thinking,
                                String toolCalls, String citations, int totalTokens, String status) {
        ChatMessageEntity entity = chatMessageMapper.selectById(messageId);
        if (entity == null || !userId.equals(entity.getUserId())) {
            log.warn("Assistant message {} not found for user {}", messageId, userId);
            return;
        }
        entity.setContent(content);
        entity.setThinking(thinking);
        entity.setToolCalls(toolCalls);
        entity.setCitations(citations);
        entity.setTotalTokens(totalTokens);
        entity.setStatus(status);
        chatMessageMapper.updateById(entity);
        touch(entity.getConversationId(), null, LocalDateTime.now());
    }

    @Override
    public void recordUsage(String requestId, String userId, Long conversationId, String model,
                            int promptTokens, int completionTokens, int reasoningTokens,
                            int totalTokens, String source) {
        TokenUsageEntity entity = new TokenUsageEntity();
        entity.setRequestId(requestId);
        entity.setUserId(userId);
        entity.setConversationId(conversationId);
        entity.setModel(model);
        entity.setPromptTokens(promptTokens);
        entity.setCompletionTokens(completionTokens);
        entity.setReasoningTokens(reasoningTokens);
        entity.setTotalTokens(totalTokens);
        entity.setSource(source);
        entity.setCreatedAt(LocalDateTime.now());
        try {
            tokenUsageMapper.insert(entity);
        } catch (DuplicateKeyException ex) {
            log.debug("token usage already recorded for request {}", requestId);
        }
    }

    private void touch(Long conversationId, List<String> modes, LocalDateTime now) {
        ConversationEntity conversation = conversationMapper.selectById(conversationId);
        if (conversation == null) {
            return;
        }
        conversation.setUpdatedAt(now);
        if (modes != null) {
            conversation.setModes(String.join(",", modes));
        }
        conversationMapper.updateById(conversation);
    }

    private static ConversationRecord toRecord(ConversationEntity entity) {
        return new ConversationRecord(entity.getId(), entity.getUserId(), entity.getTitle(),
                splitModes(entity.getModes()), entity.getCity(), entity.getStartDate(),
                entity.getEndDate(), entity.getGroupId(), entity.getUpdatedAt());
    }

    private static ConversationGroupRecord toRecord(ConversationGroupEntity entity) {
        return new ConversationGroupRecord(entity.getId(), entity.getUserId(), entity.getName(),
                entity.getCreatedAt());
    }

    private static MessageRecord toRecord(ChatMessageEntity entity) {
        return new MessageRecord(entity.getId(), entity.getSeq() == null ? 0 : entity.getSeq(),
                entity.getRole(), entity.getContent(), entity.getThinking(),
                splitModes(entity.getModes()), entity.getToolCalls(),
                entity.getCitations(), entity.getTotalTokens() == null ? 0 : entity.getTotalTokens(),
                entity.getStatus(), entity.getCreatedAt());
    }

    private static List<String> splitModes(String modes) {
        if (modes == null || modes.isBlank()) {
            return List.of();
        }
        return new ArrayList<>(Arrays.stream(modes.split(","))
                .map(String::trim)
                .filter(value -> !value.isEmpty())
                .toList());
    }

    private static String truncate(String value, int max) {
        if (value == null) {
            return "";
        }
        return value.length() <= max ? value : value.substring(0, max);
    }
}
