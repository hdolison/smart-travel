package com.smarttravel.knowledge.domain;

import com.smarttravel.shared.api.PageResponse;

import java.time.LocalDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Optional;

public interface KnowledgeStorePort {

    KnowledgeBase ensureBase(String userId);

    Optional<KnowledgeDocument> findOwned(Long documentId, String userId);

    Optional<KnowledgeDocument> findById(Long documentId);

    Optional<KnowledgeDocument> findBySha(Long kbId, String sha256);

    PageResponse<KnowledgeDocument> pageDocuments(String userId, Long kbId, String status,
                                                  String keyword, int page, int size);

    int countDocuments(String userId);

    long sumFileBytes(String userId);

    KnowledgeDocument createDraft(String userId, Long kbId, String fileName, String fileExt,
                                  String mimeType, long fileSize, String sha256);

    void setObjectKey(Long documentId, String objectKey);

    void markQueued(Long documentId, LocalDateTime queuedAt);

    void applyProgress(Long documentId, DocumentStatus status);

    void markReady(Long documentId, int pageCount, int chunkCount, int imageCount,
                   LocalDateTime readyAt);

    void markFailed(Long documentId, String errorCode, String errorMessage);

    void resetForRetry(Long documentId);

    void markDeleting(Long documentId);

    void markDeleted(Long documentId, LocalDateTime deletedAt);

    boolean appendEvent(KnowledgeEvent event);

    PageResponse<KnowledgeEvent> pageDocumentEvents(Long documentId, String userId, int page, int size);

    PageResponse<KnowledgeEvent> pageHistory(String userId, boolean all, String targetUserId,
                                             Long documentId, String stage, String status,
                                             int page, int size);

    PageResponse<KnowledgeHistoryDocument> pageHistoryDocuments(String userId, boolean all,
                                                                String targetUserId, int page, int size);

    Map<Long, String> findFileNames(Collection<Long> documentIds);

    void saveAssets(List<KnowledgeAsset> assets);

    Optional<KnowledgeAsset> findAssetOwned(Long imageId, String userId);

    List<KnowledgeAsset> findAssets(Long documentId, Collection<String> objectKeys);

    List<KnowledgeDocument> findByIds(String userId, Collection<Long> documentIds);
}
