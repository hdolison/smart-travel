package com.smarttravel.knowledge.application;

import com.smarttravel.knowledge.domain.KnowledgeAsset;
import com.smarttravel.knowledge.domain.KnowledgeDocument;
import com.smarttravel.knowledge.domain.KnowledgeHit;
import com.smarttravel.knowledge.domain.KnowledgeRecall;
import com.smarttravel.knowledge.domain.KnowledgeRecallPort;
import com.smarttravel.knowledge.domain.KnowledgeStorePort;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;

@Service
public class KnowledgeQueryService {

    private final KnowledgeStorePort store;
    private final KnowledgeRecallPort recallPort;

    public KnowledgeQueryService(KnowledgeStorePort store, KnowledgeRecallPort recallPort) {
        this.store = store;
        this.recallPort = recallPort;
    }

    public KnowledgeSearchResult search(String userId, String query, int topK) {
        if (query == null || query.isBlank()) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR, "知识库检索词不能为空");
        }
        var base = store.ensureBase(userId);
        KnowledgeRecall recall = recallPort.recall(userId, base.id(), query.trim(),
                Math.max(1, Math.min(topK, 8)));
        if (recall.hits().isEmpty()) {
            return new KnowledgeSearchResult(List.of(), List.of(), recall.degraded());
        }

        List<Long> ids = recall.hits().stream().map(KnowledgeHit::documentId).distinct().toList();
        Map<Long, KnowledgeDocument> documents = store.findByIds(userId, ids).stream()
                .filter(document -> document.status() == com.smarttravel.knowledge.domain.DocumentStatus.READY)
                .collect(Collectors.toMap(KnowledgeDocument::id, Function.identity()));
        Map<Long, java.util.Set<String>> keysByDocument = new HashMap<>();
        for (KnowledgeHit hit : recall.hits()) {
            if (hit.imageKeys() != null) {
                keysByDocument.computeIfAbsent(hit.documentId(), id -> new java.util.LinkedHashSet<>())
                        .addAll(hit.imageKeys());
            }
        }
        Map<Long, Map<String, KnowledgeAsset>> assetsByDocument = new HashMap<>();

        List<KnowledgeSearchResult.Chunk> chunks = new ArrayList<>();
        List<KnowledgeSearchResult.Citation> citations = new ArrayList<>();
        int index = 0;
        for (KnowledgeHit hit : recall.hits()) {
            KnowledgeDocument document = documents.get(hit.documentId());
            if (document == null) {
                continue;
            }
            index++;
            String ref = "K" + index;
            Map<String, KnowledgeAsset> assets = assetsByDocument.computeIfAbsent(document.id(),
                    id -> assetMap(store.findAssets(id, keysByDocument.getOrDefault(id, java.util.Set.of()))));
            List<Long> imageIds = new ArrayList<>();
            if (hit.imageKeys() != null) {
                for (String key : hit.imageKeys()) {
                    KnowledgeAsset asset = assets.get(key);
                    if (asset != null && !imageIds.contains(asset.id())) {
                        imageIds.add(asset.id());
                    }
                }
            }
            String content = hit.content() == null ? "" : hit.content().trim();
            chunks.add(new KnowledgeSearchResult.Chunk(ref, document.id(), document.fileName(),
                    hit.pageNo(), hit.titlePath(), truncate(content, 1600), !imageIds.isEmpty()));
            citations.add(new KnowledgeSearchResult.Citation(ref, document.id(), document.fileName(),
                    hit.pageNo(), hit.titlePath(), truncate(content, 300), List.copyOf(imageIds),
                    hit.rerankScore()));
        }
        return new KnowledgeSearchResult(List.copyOf(chunks), List.copyOf(citations), recall.degraded());
    }

    private Map<String, KnowledgeAsset> assetMap(List<KnowledgeAsset> assets) {
        Map<String, KnowledgeAsset> result = new LinkedHashMap<>();
        for (KnowledgeAsset asset : assets) {
            result.put(asset.objectKey(), asset);
        }
        return result;
    }

    private static String truncate(String value, int max) {
        return value.length() <= max ? value : value.substring(0, max);
    }

    public record KnowledgeSearchResult(List<Chunk> chunks, List<Citation> citations,
                                        boolean degraded) {

        public record Chunk(String ref, long documentId, String fileName, Integer pageNo,
                            String titlePath, String content, boolean hasImages) {
        }

        public record Citation(String ref, long documentId, String fileName, Integer pageNo,
                               String titlePath, String snippet, List<Long> imageAssetIds,
                               Double rerankScore) {
        }
    }
}
