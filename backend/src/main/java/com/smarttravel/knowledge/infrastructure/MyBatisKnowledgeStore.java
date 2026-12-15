package com.smarttravel.knowledge.infrastructure;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.core.metadata.IPage;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.smarttravel.knowledge.domain.DocumentStatus;
import com.smarttravel.knowledge.domain.KnowledgeAsset;
import com.smarttravel.knowledge.domain.KnowledgeBase;
import com.smarttravel.knowledge.domain.KnowledgeDocument;
import com.smarttravel.knowledge.domain.KnowledgeEvent;
import com.smarttravel.knowledge.domain.KnowledgeHistoryDocument;
import com.smarttravel.knowledge.domain.KnowledgeStorePort;
import com.smarttravel.shared.api.PageResponse;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.stream.Collectors;

@Component
public class MyBatisKnowledgeStore implements KnowledgeStorePort {

    private final KnowledgeBaseMapper baseMapper;
    private final KnowledgeDocumentMapper documentMapper;
    private final KnowledgeEventMapper eventMapper;
    private final KnowledgeAssetMapper assetMapper;

    public MyBatisKnowledgeStore(KnowledgeBaseMapper baseMapper,
                                 KnowledgeDocumentMapper documentMapper,
                                 KnowledgeEventMapper eventMapper,
                                 KnowledgeAssetMapper assetMapper) {
        this.baseMapper = baseMapper;
        this.documentMapper = documentMapper;
        this.eventMapper = eventMapper;
        this.assetMapper = assetMapper;
    }

    @Override
    public KnowledgeBase ensureBase(String userId) {
        KnowledgeBaseEntity existing = baseMapper.selectOne(
                new LambdaQueryWrapper<KnowledgeBaseEntity>()
                        .eq(KnowledgeBaseEntity::getUserId, userId)
                        .last("LIMIT 1"));
        if (existing != null) {
            return toRecord(existing);
        }
        KnowledgeBaseEntity entity = new KnowledgeBaseEntity();
        entity.setUserId(userId);
        entity.setName("我的知识库");
        entity.setStatus("ACTIVE");
        entity.setCreatedAt(LocalDateTime.now());
        entity.setUpdatedAt(LocalDateTime.now());
        try {
            baseMapper.insert(entity);
            return toRecord(entity);
        } catch (DuplicateKeyException ex) {
            KnowledgeBaseEntity raced = baseMapper.selectOne(
                    new LambdaQueryWrapper<KnowledgeBaseEntity>()
                            .eq(KnowledgeBaseEntity::getUserId, userId)
                            .last("LIMIT 1"));
            if (raced == null) {
                throw ex;
            }
            return toRecord(raced);
        }
    }

    @Override
    public Optional<KnowledgeDocument> findOwned(Long documentId, String userId) {
        KnowledgeDocumentEntity entity = documentMapper.selectById(documentId);
        if (entity == null || !userId.equals(entity.getUserId())
                || (entity.getDeleted() != null && entity.getDeleted() == 1)) {
            return Optional.empty();
        }
        return Optional.of(toRecord(entity));
    }

    @Override
    public Optional<KnowledgeDocument> findById(Long documentId) {
        KnowledgeDocumentEntity entity = documentMapper.selectById(documentId);
        return entity == null ? Optional.empty() : Optional.of(toRecord(entity));
    }

    @Override
    public Optional<KnowledgeDocument> findBySha(Long kbId, String sha256) {
        KnowledgeDocumentEntity entity = documentMapper.selectOne(
                new LambdaQueryWrapper<KnowledgeDocumentEntity>()
                        .eq(KnowledgeDocumentEntity::getKbId, kbId)
                        .eq(KnowledgeDocumentEntity::getContentSha256, sha256)
                        .ne(KnowledgeDocumentEntity::getStatus, DocumentStatus.DELETED.name())
                        .orderByDesc(KnowledgeDocumentEntity::getId)
                        .last("LIMIT 1"));
        return entity == null ? Optional.empty() : Optional.of(toRecord(entity));
    }

    @Override
    public PageResponse<KnowledgeDocument> pageDocuments(String userId, Long kbId, String status,
                                                         String keyword, int page, int size) {
        LambdaQueryWrapper<KnowledgeDocumentEntity> query =
                new LambdaQueryWrapper<KnowledgeDocumentEntity>()
                        .eq(KnowledgeDocumentEntity::getUserId, userId)
                        .eq(KnowledgeDocumentEntity::getKbId, kbId)
                        .eq(status != null && !status.isBlank(), KnowledgeDocumentEntity::getStatus, status)
                        .like(keyword != null && !keyword.isBlank(), KnowledgeDocumentEntity::getFileName, keyword)
                        .ne(KnowledgeDocumentEntity::getStatus, DocumentStatus.DELETED.name())
                        .orderByDesc(KnowledgeDocumentEntity::getCreatedAt);
        Page<KnowledgeDocumentEntity> result = documentMapper.selectPage(new Page<>(page, size), query);
        return PageResponse.of((int) result.getCurrent(), (int) result.getSize(), result.getTotal(),
                result.getRecords().stream().map(MyBatisKnowledgeStore::toRecord).toList());
    }

    @Override
    public int countDocuments(String userId) {
        Long count = documentMapper.selectCount(new LambdaQueryWrapper<KnowledgeDocumentEntity>()
                .eq(KnowledgeDocumentEntity::getUserId, userId)
                .ne(KnowledgeDocumentEntity::getStatus, DocumentStatus.DELETED.name()));
        return count == null ? 0 : count.intValue();
    }

    @Override
    public KnowledgeDocument createDraft(String userId, Long kbId, String fileName, String fileExt,
                                         String mimeType, long fileSize, String sha256) {
        LocalDateTime now = LocalDateTime.now();
        KnowledgeDocumentEntity entity = new KnowledgeDocumentEntity();
        entity.setKbId(kbId);
        entity.setUserId(userId);
        entity.setFileName(fileName);
        entity.setFileExt(fileExt);
        entity.setMimeType(mimeType);
        entity.setFileSize(fileSize);
        entity.setContentSha256(sha256);
        entity.setStatus(DocumentStatus.UPLOADED.name());
        entity.setRetryCount(0);
        entity.setPageCount(0);
        entity.setChunkCount(0);
        entity.setImageCount(0);
        entity.setCreatedAt(now);
        entity.setUpdatedAt(now);
        entity.setDeleted(0);
        documentMapper.insert(entity);
        return toRecord(entity);
    }

    @Override
    public void setObjectKey(Long documentId, String objectKey) {
        documentMapper.update(null, new LambdaUpdateWrapper<KnowledgeDocumentEntity>()
                .eq(KnowledgeDocumentEntity::getId, documentId)
                .set(KnowledgeDocumentEntity::getSourceObjectKey, objectKey)
                .set(KnowledgeDocumentEntity::getUpdatedAt, LocalDateTime.now()));
    }

    @Override
    public void markQueued(Long documentId, LocalDateTime queuedAt) {
        documentMapper.update(null, new LambdaUpdateWrapper<KnowledgeDocumentEntity>()
                .eq(KnowledgeDocumentEntity::getId, documentId)
                .in(KnowledgeDocumentEntity::getStatus,
                        DocumentStatus.UPLOADED.name(), DocumentStatus.FAILED.name(),
                        DocumentStatus.QUEUED.name())
                .set(KnowledgeDocumentEntity::getStatus, DocumentStatus.QUEUED.name())
                .set(KnowledgeDocumentEntity::getQueuedAt, queuedAt)
                .set(KnowledgeDocumentEntity::getErrorCode, null)
                .set(KnowledgeDocumentEntity::getErrorMessage, null)
                .set(KnowledgeDocumentEntity::getUpdatedAt, queuedAt));
    }

    @Override
    public void applyProgress(Long documentId, DocumentStatus status) {
        documentMapper.update(null, new LambdaUpdateWrapper<KnowledgeDocumentEntity>()
                .eq(KnowledgeDocumentEntity::getId, documentId)
                .in(KnowledgeDocumentEntity::getStatus,
                        DocumentStatus.QUEUED.name(), DocumentStatus.PARSING.name(),
                        DocumentStatus.CHUNKING.name(), DocumentStatus.EMBEDDING.name(),
                        DocumentStatus.INDEXING.name())
                .ne(KnowledgeDocumentEntity::getStatus, status.name())
                .set(KnowledgeDocumentEntity::getStatus, status.name())
                .set(KnowledgeDocumentEntity::getUpdatedAt, LocalDateTime.now()));
    }

    @Override
    public void markReady(Long documentId, int pageCount, int chunkCount, int imageCount,
                          LocalDateTime readyAt) {
        documentMapper.update(null, new LambdaUpdateWrapper<KnowledgeDocumentEntity>()
                .eq(KnowledgeDocumentEntity::getId, documentId)
                .in(KnowledgeDocumentEntity::getStatus,
                        DocumentStatus.QUEUED.name(), DocumentStatus.PARSING.name(),
                        DocumentStatus.CHUNKING.name(), DocumentStatus.EMBEDDING.name(),
                        DocumentStatus.INDEXING.name())
                .set(KnowledgeDocumentEntity::getStatus, DocumentStatus.READY.name())
                .set(KnowledgeDocumentEntity::getPageCount, pageCount)
                .set(KnowledgeDocumentEntity::getChunkCount, chunkCount)
                .set(KnowledgeDocumentEntity::getImageCount, imageCount)
                .set(KnowledgeDocumentEntity::getErrorCode, null)
                .set(KnowledgeDocumentEntity::getErrorMessage, null)
                .set(KnowledgeDocumentEntity::getReadyAt, readyAt)
                .set(KnowledgeDocumentEntity::getUpdatedAt, readyAt));
    }

    @Override
    public void markFailed(Long documentId, String errorCode, String errorMessage) {
        documentMapper.update(null, new LambdaUpdateWrapper<KnowledgeDocumentEntity>()
                .eq(KnowledgeDocumentEntity::getId, documentId)
                .notIn(KnowledgeDocumentEntity::getStatus,
                        DocumentStatus.READY.name(), DocumentStatus.DELETING.name(),
                        DocumentStatus.DELETED.name())
                .set(KnowledgeDocumentEntity::getStatus, DocumentStatus.FAILED.name())
                .set(KnowledgeDocumentEntity::getErrorCode, errorCode)
                .set(KnowledgeDocumentEntity::getErrorMessage, truncate(errorMessage, 500))
                .set(KnowledgeDocumentEntity::getUpdatedAt, LocalDateTime.now()));
    }

    @Override
    public void resetForRetry(Long documentId) {
        documentMapper.update(null, new LambdaUpdateWrapper<KnowledgeDocumentEntity>()
                .eq(KnowledgeDocumentEntity::getId, documentId)
                .set(KnowledgeDocumentEntity::getStatus, DocumentStatus.UPLOADED.name())
                .set(KnowledgeDocumentEntity::getErrorCode, null)
                .set(KnowledgeDocumentEntity::getErrorMessage, null)
                .setSql("retry_count = retry_count + 1")
                .set(KnowledgeDocumentEntity::getUpdatedAt, LocalDateTime.now()));
    }

    @Override
    public void markDeleting(Long documentId) {
        documentMapper.update(null, new LambdaUpdateWrapper<KnowledgeDocumentEntity>()
                .eq(KnowledgeDocumentEntity::getId, documentId)
                .in(KnowledgeDocumentEntity::getStatus,
                        DocumentStatus.UPLOADED.name(), DocumentStatus.READY.name(),
                        DocumentStatus.FAILED.name(), DocumentStatus.DELETING.name())
                .set(KnowledgeDocumentEntity::getStatus, DocumentStatus.DELETING.name())
                .set(KnowledgeDocumentEntity::getUpdatedAt, LocalDateTime.now()));
    }

    @Override
    public void markDeleted(Long documentId, LocalDateTime deletedAt) {
        documentMapper.update(null, new LambdaUpdateWrapper<KnowledgeDocumentEntity>()
                .eq(KnowledgeDocumentEntity::getId, documentId)
                .set(KnowledgeDocumentEntity::getStatus, DocumentStatus.DELETED.name())
                .set(KnowledgeDocumentEntity::getDeletedAt, deletedAt)
                .set(KnowledgeDocumentEntity::getUpdatedAt, deletedAt));
    }

    @Override
    public boolean appendEvent(KnowledgeEvent event) {
        KnowledgeEventEntity entity = new KnowledgeEventEntity();
        entity.setEventId(event.eventId());
        entity.setDocumentId(event.documentId());
        entity.setKbId(event.kbId());
        entity.setUserId(event.userId());
        entity.setStage(event.stage());
        entity.setStatus(event.status());
        entity.setAttempt(event.attempt());
        entity.setMessage(truncate(event.message(), 500));
        entity.setDetail(event.detail());
        entity.setTraceId(event.traceId());
        entity.setOccurredAt(event.occurredAt() == null ? LocalDateTime.now() : event.occurredAt());
        entity.setCreatedAt(LocalDateTime.now());
        try {
            eventMapper.insert(entity);
            return true;
        } catch (DuplicateKeyException ex) {
            return false;
        }
    }

    @Override
    public PageResponse<KnowledgeEvent> pageDocumentEvents(Long documentId, String userId,
                                                          int page, int size) {
        Page<KnowledgeEventEntity> result = eventMapper.selectPage(new Page<>(page, size),
                new LambdaQueryWrapper<KnowledgeEventEntity>()
                        .eq(KnowledgeEventEntity::getDocumentId, documentId)
                        .eq(KnowledgeEventEntity::getUserId, userId)
                        .orderByDesc(KnowledgeEventEntity::getOccurredAt)
                        .orderByDesc(KnowledgeEventEntity::getId));
        return PageResponse.of((int) result.getCurrent(), (int) result.getSize(), result.getTotal(),
                result.getRecords().stream().map(MyBatisKnowledgeStore::toRecord).toList());
    }

    @Override
    public PageResponse<KnowledgeEvent> pageHistory(String userId, boolean all, String targetUserId,
                                                    Long documentId, String stage, String status,
                                                    int page, int size) {
        LambdaQueryWrapper<KnowledgeEventEntity> query = new LambdaQueryWrapper<KnowledgeEventEntity>()
                .eq(!all, KnowledgeEventEntity::getUserId, userId)
                .eq(all && targetUserId != null && !targetUserId.isBlank(),
                        KnowledgeEventEntity::getUserId, targetUserId)
                .eq(documentId != null, KnowledgeEventEntity::getDocumentId, documentId)
                .eq(stage != null && !stage.isBlank(), KnowledgeEventEntity::getStage, stage)
                .eq(status != null && !status.isBlank(), KnowledgeEventEntity::getStatus, status)
                .orderByDesc(KnowledgeEventEntity::getOccurredAt)
                .orderByDesc(KnowledgeEventEntity::getId);
        Page<KnowledgeEventEntity> result = eventMapper.selectPage(new Page<>(page, size), query);
        return PageResponse.of((int) result.getCurrent(), (int) result.getSize(), result.getTotal(),
                result.getRecords().stream().map(MyBatisKnowledgeStore::toRecord).toList());
    }

    @Override
    public long sumFileBytes(String userId) {
        return documentMapper.selectList(new LambdaQueryWrapper<KnowledgeDocumentEntity>()
                        .select(KnowledgeDocumentEntity::getFileSize)
                        .eq(KnowledgeDocumentEntity::getUserId, userId)
                        .notIn(KnowledgeDocumentEntity::getStatus,
                                DocumentStatus.DELETED.name(), DocumentStatus.DELETING.name()))
                .stream()
                .mapToLong(entity -> entity.getFileSize() == null ? 0L : entity.getFileSize())
                .sum();
    }

    @Override
    public PageResponse<KnowledgeHistoryDocument> pageHistoryDocuments(String userId, boolean all,
                                                                       String targetUserId, int page, int size) {
        IPage<KnowledgeEventMapper.HistoryDocumentRow> result = eventMapper.pageHistoryDocuments(
                new Page<>(page, size), userId, all, targetUserId);
        return PageResponse.of((int) result.getCurrent(), (int) result.getSize(), result.getTotal(),
                result.getRecords().stream()
                        .map(row -> new KnowledgeHistoryDocument(row.getDocumentId(), row.getFileName(),
                                row.getUserId(), row.getLatestStage(), row.getLatestStatus(),
                                row.getLatestAt(), row.getEventCount() == null ? 0 : row.getEventCount()))
                        .toList());
    }

    @Override
    public Map<Long, String> findFileNames(Collection<Long> documentIds) {
        if (documentIds == null || documentIds.isEmpty()) {
            return Map.of();
        }
        return documentMapper.selectList(new LambdaQueryWrapper<KnowledgeDocumentEntity>()
                        .select(KnowledgeDocumentEntity::getId, KnowledgeDocumentEntity::getFileName)
                        .in(KnowledgeDocumentEntity::getId, documentIds))
                .stream()
                .collect(Collectors.toMap(
                        KnowledgeDocumentEntity::getId,
                        entity -> entity.getFileName() == null ? "" : entity.getFileName(),
                        (left, right) -> left));
    }

    @Override
    @Transactional
    public void saveAssets(List<KnowledgeAsset> assets) {
        LocalDateTime now = LocalDateTime.now();
        for (KnowledgeAsset asset : assets) {
            KnowledgeAssetEntity entity = new KnowledgeAssetEntity();
            entity.setDocumentId(asset.documentId());
            entity.setKbId(asset.kbId());
            entity.setUserId(asset.userId());
            entity.setObjectKey(asset.objectKey());
            entity.setFigureRef(asset.figureRef());
            entity.setPageNo(asset.pageNo());
            entity.setMimeType(asset.mimeType());
            entity.setWidth(asset.width());
            entity.setHeight(asset.height());
            entity.setFileSize(asset.fileSize());
            entity.setCaption(truncate(asset.caption(), 1000));
            entity.setCreatedAt(now);
            try {
                assetMapper.insert(entity);
            } catch (DuplicateKeyException ignored) {
                // idempotent worker event
            }
        }
    }

    @Override
    public Optional<KnowledgeAsset> findAssetOwned(Long imageId, String userId) {
        KnowledgeAssetEntity entity = assetMapper.selectById(imageId);
        if (entity == null || !userId.equals(entity.getUserId())) {
            return Optional.empty();
        }
        return Optional.of(toRecord(entity));
    }

    @Override
    public List<KnowledgeAsset> findAssets(Long documentId, Collection<String> objectKeys) {
        if (objectKeys == null || objectKeys.isEmpty()) {
            return List.of();
        }
        return assetMapper.selectList(new LambdaQueryWrapper<KnowledgeAssetEntity>()
                        .eq(KnowledgeAssetEntity::getDocumentId, documentId)
                        .in(KnowledgeAssetEntity::getObjectKey, objectKeys))
                .stream().map(MyBatisKnowledgeStore::toRecord).toList();
    }

    @Override
    public List<KnowledgeDocument> findByIds(String userId, Collection<Long> documentIds) {
        if (documentIds == null || documentIds.isEmpty()) {
            return List.of();
        }
        return documentMapper.selectList(new LambdaQueryWrapper<KnowledgeDocumentEntity>()
                        .eq(KnowledgeDocumentEntity::getUserId, userId)
                        .in(KnowledgeDocumentEntity::getId, documentIds)
                        .ne(KnowledgeDocumentEntity::getStatus, DocumentStatus.DELETED.name()))
                .stream().map(MyBatisKnowledgeStore::toRecord).toList();
    }

    private static KnowledgeBase toRecord(KnowledgeBaseEntity entity) {
        return new KnowledgeBase(entity.getId(), entity.getUserId(), entity.getName(),
                entity.getStatus(), entity.getCreatedAt(), entity.getUpdatedAt());
    }

    private static KnowledgeDocument toRecord(KnowledgeDocumentEntity entity) {
        return new KnowledgeDocument(entity.getId(), entity.getKbId(), entity.getUserId(),
                entity.getFileName(), entity.getFileExt(), entity.getMimeType(),
                entity.getFileSize() == null ? 0 : entity.getFileSize(),
                entity.getContentSha256(), entity.getSourceObjectKey(),
                DocumentStatus.valueOf(entity.getStatus()), entity.getErrorCode(),
                entity.getErrorMessage(), value(entity.getRetryCount()),
                value(entity.getPageCount()), value(entity.getChunkCount()),
                value(entity.getImageCount()), entity.getQueuedAt(), entity.getReadyAt(),
                entity.getCreatedAt(), entity.getUpdatedAt());
    }

    private static KnowledgeEvent toRecord(KnowledgeEventEntity entity) {
        return new KnowledgeEvent(entity.getEventId(), entity.getDocumentId(), entity.getKbId(),
                entity.getUserId(), entity.getStage(), entity.getStatus(), value(entity.getAttempt()),
                entity.getMessage(), entity.getDetail(), entity.getTraceId(), entity.getOccurredAt());
    }

    private static KnowledgeAsset toRecord(KnowledgeAssetEntity entity) {
        return new KnowledgeAsset(entity.getId(), entity.getDocumentId(), entity.getKbId(),
                entity.getUserId(), entity.getObjectKey(), entity.getFigureRef(), entity.getPageNo(),
                entity.getMimeType(), value(entity.getWidth()), value(entity.getHeight()),
                entity.getFileSize() == null ? 0 : entity.getFileSize(), entity.getCaption());
    }

    private static int value(Integer number) {
        return number == null ? 0 : number;
    }

    private static String truncate(String value, int max) {
        if (value == null) {
            return null;
        }
        return value.length() <= max ? value : value.substring(0, max);
    }
}
