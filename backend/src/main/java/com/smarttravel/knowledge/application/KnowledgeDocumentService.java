package com.smarttravel.knowledge.application;

import com.smarttravel.config.AppProperties;
import com.smarttravel.knowledge.domain.DocumentStatus;
import com.smarttravel.knowledge.domain.KnowledgeAsset;
import com.smarttravel.knowledge.domain.KnowledgeBase;
import com.smarttravel.knowledge.domain.KnowledgeDocument;
import com.smarttravel.knowledge.domain.KnowledgeEvent;
import com.smarttravel.knowledge.domain.KnowledgeHistoryDocument;
import com.smarttravel.knowledge.domain.KnowledgeStorePort;
import com.smarttravel.knowledge.infrastructure.RabbitKnowledgePublisher;
import com.smarttravel.knowledge.infrastructure.RabbitKnowledgePublisher.KnowledgeQueueException;
import com.smarttravel.quota.application.QuotaService;
import com.smarttravel.shared.api.PageResponse;
import com.smarttravel.shared.api.TraceIdFilter;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import org.slf4j.MDC;
import org.springframework.stereotype.Service;

import java.io.InputStream;
import java.time.LocalDateTime;
import java.util.Collection;
import java.util.Map;

@Service
public class KnowledgeDocumentService {

    private final KnowledgeStorePort store;
    private final com.smarttravel.knowledge.domain.ObjectStoragePort storage;
    private final RabbitKnowledgePublisher publisher;
    private final QuotaService quotaService;
    private final AppProperties properties;

    public KnowledgeDocumentService(KnowledgeStorePort store,
                                    com.smarttravel.knowledge.domain.ObjectStoragePort storage,
                                    RabbitKnowledgePublisher publisher,
                                    QuotaService quotaService,
                                    AppProperties properties) {
        this.store = store;
        this.storage = storage;
        this.publisher = publisher;
        this.quotaService = quotaService;
        this.properties = properties;
    }

    public KnowledgeBaseInfo base(String userId) {
        requireEnabled();
        KnowledgeBase base = store.ensureBase(userId);
        AppProperties.Knowledge config = properties.getKnowledge();
        return new KnowledgeBaseInfo(base.id(), base.name(), store.countDocuments(userId),
                config.getMaxDocumentsPerUser(), config.getMaxFileBytes(),
                store.sumFileBytes(userId), config.getMaxTotalBytes(),
                quotaService.isUnlimited(userId));
    }

    public PageResponse<KnowledgeDocument> documents(String userId, String status, String keyword,
                                                     int page, int size) {
        requireEnabled();
        KnowledgeBase base = store.ensureBase(userId);
        return store.pageDocuments(userId, base.id(), status, keyword, page, size);
    }

    public KnowledgeDocument requireOwned(Long documentId, String userId) {
        return store.findOwned(documentId, userId)
                .orElseThrow(() -> new DomainException(ErrorCode.NOT_FOUND, "文档不存在"));
    }

    public KnowledgeDocument delete(Long documentId, String userId) {
        requireEnabled();
        KnowledgeDocument document = requireOwned(documentId, userId);
        if (document.status() == DocumentStatus.DELETED || document.status() == DocumentStatus.DELETING) {
            return document;
        }
        if (!document.status().deletable()) {
            throw new DomainException(ErrorCode.CONFLICT, "文档正在处理中，请完成后再删除");
        }
        store.markDeleting(document.id());
        append(document, "DELETING", "OK", 0, "已提交删除任务");
        KnowledgeDocument deleting = store.findOwned(document.id(), userId).orElse(document);
        try {
            publisher.publishDelete(deleting, 0, MDC.get(TraceIdFilter.MDC_KEY));
        } catch (KnowledgeQueueException ex) {
            // keep DELETING so the document is not surfaced as usable while cleanup is pending
        }
        return store.findOwned(document.id(), userId).orElse(deleting);
    }

    public KnowledgeDocument retry(Long documentId, String userId) {
        requireEnabled();
        KnowledgeDocument document = requireOwned(documentId, userId);
        if (document.status() != DocumentStatus.FAILED) {
            throw new DomainException(ErrorCode.CONFLICT, "只有失败文档可以重试");
        }
        if (document.retryCount() >= 5) {
            throw new DomainException(ErrorCode.CONFLICT, "文档重试次数已达上限");
        }
        if (document.sourceObjectKey() == null || document.sourceObjectKey().isBlank()) {
            throw new DomainException(ErrorCode.CONFLICT, "原始文件不存在，无法重试");
        }
        store.resetForRetry(document.id());
        KnowledgeDocument retried = store.findOwned(document.id(), userId).orElse(document);
        int attempt = retried.retryCount();
        append(retried, "QUEUED", "OK", attempt, "重新提交解析任务");
        try {
            publisher.publishParse(retried, attempt, MDC.get(TraceIdFilter.MDC_KEY));
            store.markQueued(document.id(), LocalDateTime.now());
        } catch (KnowledgeQueueException ex) {
            store.markFailed(document.id(), "QUEUE_UNAVAILABLE", "任务队列暂时不可用");
            throw new DomainException(ErrorCode.DEPENDENCY_UNAVAILABLE, "任务队列暂时不可用，请稍后重试");
        }
        return store.findOwned(document.id(), userId).orElse(retried);
    }

    public PageResponse<KnowledgeEvent> events(Long documentId, String userId, int page, int size) {
        requireEnabled();
        requireOwned(documentId, userId);
        return store.pageDocumentEvents(documentId, userId, page, size);
    }

    public PageResponse<KnowledgeEvent> history(String userId, String scope, String targetUserId,
                                                Long documentId, String stage, String status,
                                                int page, int size) {
        requireEnabled();
        boolean all = "all".equalsIgnoreCase(scope);
        if (all && !quotaService.isUnlimited(userId)) {
            throw new DomainException(ErrorCode.FORBIDDEN, "仅白名单用户可查看全部上传历史");
        }
        return store.pageHistory(userId, all, targetUserId, documentId, stage, status, page, size);
    }

    public Map<Long, String> fileNames(Collection<Long> documentIds) {
        return store.findFileNames(documentIds);
    }

    public PageResponse<KnowledgeHistoryDocument> historyDocuments(String userId, String scope,
                                                                   String targetUserId, int page, int size) {
        requireEnabled();
        boolean all = "all".equalsIgnoreCase(scope);
        if (all && !quotaService.isUnlimited(userId)) {
            throw new DomainException(ErrorCode.FORBIDDEN, "仅白名单用户可查看全部上传历史");
        }
        return store.pageHistoryDocuments(userId, all, targetUserId, page, size);
    }

    public KnowledgeAsset asset(Long imageId, String userId) {
        requireEnabled();
        KnowledgeAsset asset = store.findAssetOwned(imageId, userId)
                .orElseThrow(() -> new DomainException(ErrorCode.NOT_FOUND, "图片不存在"));
        KnowledgeDocument document = requireOwned(asset.documentId(), userId);
        if (document.status() == DocumentStatus.DELETED || document.status() == DocumentStatus.DELETING) {
            throw new DomainException(ErrorCode.NOT_FOUND, "图片已删除");
        }
        return asset;
    }

    public InputStream imageStream(KnowledgeAsset asset) {
        return storage.get(asset.objectKey());
    }

    private void append(KnowledgeDocument document, String stage, String status,
                        int attempt, String message) {
        store.appendEvent(new KnowledgeEvent(
                "doc:" + document.id() + ":" + stage + ":" + attempt,
                document.id(), document.kbId(), document.userId(), stage, status, attempt,
                message, null, MDC.get(TraceIdFilter.MDC_KEY), LocalDateTime.now()));
    }

    private void requireEnabled() {
        if (!properties.getKnowledge().isEnabled()) {
            throw new DomainException(ErrorCode.KNOWLEDGE_DISABLED, "知识库功能未开启");
        }
    }

    public record KnowledgeBaseInfo(Long id, String name, int documentCount,
                                    int maxDocuments, long maxFileBytes,
                                    long usedBytes, long maxTotalBytes, boolean unlimited) {
    }
}
