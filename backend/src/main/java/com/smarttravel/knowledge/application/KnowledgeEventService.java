package com.smarttravel.knowledge.application;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.smarttravel.knowledge.domain.DocumentStatus;
import com.smarttravel.knowledge.domain.KnowledgeAsset;
import com.smarttravel.knowledge.domain.KnowledgeDocument;
import com.smarttravel.knowledge.domain.KnowledgeEvent;
import com.smarttravel.knowledge.domain.KnowledgeStorePort;
import com.smarttravel.knowledge.domain.ObjectStoragePort;
import com.smarttravel.shared.api.TraceIdFilter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Service
public class KnowledgeEventService {

    private static final Logger log = LoggerFactory.getLogger(KnowledgeEventService.class);

    private final KnowledgeStorePort store;
    private final ObjectStoragePort storage;
    private final ObjectMapper objectMapper;

    public KnowledgeEventService(KnowledgeStorePort store, ObjectStoragePort storage,
                                 ObjectMapper objectMapper) {
        this.store = store;
        this.storage = storage;
        this.objectMapper = objectMapper;
    }

    public void handle(Map<String, Object> payload) {
        Long documentId = longValue(payload.get("documentId"));
        if (documentId == null) {
            log.warn("Discarding knowledge event without documentId: {}", payload);
            return;
        }
        KnowledgeDocument document = store.findById(documentId).orElse(null);
        if (document == null) {
            log.warn("Discarding knowledge event for unknown document {}", documentId);
            return;
        }

        String type = stringValue(payload.get("type"), "document.progress");
        String stage = stringValue(payload.get("stage"), type);
        String status = stringValue(payload.get("status"), "OK");
        int attempt = intValue(payload.get("attempt"));
        String traceId = stringValue(payload.get("traceId"), MDC.get(TraceIdFilter.MDC_KEY));
        String message = stringValue(payload.get("message"), null);

        applyState(document, type, payload);
        store.appendEvent(new KnowledgeEvent(
                stringValue(payload.get("eventId"),
                        "doc:" + documentId + ":" + stage + ":" + attempt + ":" + Instant.now()),
                documentId, document.kbId(), document.userId(), stage, status, attempt,
                message, toJson(payload), traceId, occurredAt(payload)));
    }

    private void applyState(KnowledgeDocument document, String type, Map<String, Object> payload) {
        if (document.status() == DocumentStatus.DELETED) {
            return;
        }
        switch (type) {
            case "document.ready" -> {
                if (document.status() != DocumentStatus.DELETING) {
                    store.markReady(document.id(), intValue(payload.get("pageCount")),
                            intValue(payload.get("chunkCount")), intValue(payload.get("imageCount")),
                            LocalDateTime.now());
                }
            }
            case "document.failed" -> {
                if (document.status() != DocumentStatus.DELETING) {
                    store.markFailed(document.id(),
                            stringValue(payload.get("errorCode"), "PIPELINE_FAILED"),
                            stringValue(payload.get("message"), "文档处理失败"));
                }
            }
            case "document.images" -> {
                if (document.status() != DocumentStatus.DELETING) {
                    store.saveAssets(assets(document, payload.get("images")));
                }
            }
            case "document.deleted" -> {
                store.markDeleted(document.id(), LocalDateTime.now());
                try {
                    storage.delete(document.sourceObjectKey());
                } catch (Exception ex) {
                    log.warn("Unable to delete source object for document {}", document.id(), ex);
                }
            }
            default -> applyProgress(document, stringValue(payload.get("stage"), null));
        }
    }

    private void applyProgress(KnowledgeDocument document, String stage) {
        if (document.status() == DocumentStatus.DELETING) {
            return;
        }
        DocumentStatus next;
        try {
            next = stage == null ? null : DocumentStatus.valueOf(stage);
        } catch (IllegalArgumentException ex) {
            return;
        }
        if (next == null || next.terminal() || next == DocumentStatus.DELETING) {
            return;
        }
        if (rank(next) <= rank(document.status())) {
            return;
        }
        store.applyProgress(document.id(), next);
    }

    @SuppressWarnings("unchecked")
    private List<KnowledgeAsset> assets(KnowledgeDocument document, Object raw) {
        if (!(raw instanceof List<?> list)) {
            return List.of();
        }
        List<KnowledgeAsset> assets = new ArrayList<>();
        for (Object item : list) {
            if (!(item instanceof Map<?, ?> map)) {
                continue;
            }
            Map<String, Object> values = (Map<String, Object>) map;
            String objectKey = stringValue(values.get("objectKey"), null);
            if (objectKey == null || objectKey.isBlank()) {
                continue;
            }
            assets.add(new KnowledgeAsset(null, document.id(), document.kbId(), document.userId(),
                    objectKey, stringValue(values.get("figureRef"), null),
                    nullableInt(values.get("pageNo")), stringValue(values.get("mimeType"), "image/png"),
                    intValue(values.get("width")), intValue(values.get("height")),
                    longValue(values.get("fileSize")) == null ? 0 : longValue(values.get("fileSize")),
                    stringValue(values.get("caption"), null)));
        }
        return assets;
    }

    private String toJson(Map<String, Object> payload) {
        try {
            return objectMapper.writeValueAsString(payload);
        } catch (Exception ex) {
            return null;
        }
    }

    private static LocalDateTime occurredAt(Map<String, Object> payload) {
        Object value = payload.get("occurredAt");
        if (value instanceof String text && !text.isBlank()) {
            try {
                return LocalDateTime.ofInstant(Instant.parse(text), ZoneId.systemDefault());
            } catch (Exception ignored) {
                // fall through
            }
        }
        return LocalDateTime.now();
    }

    private static int rank(DocumentStatus status) {
        return switch (status) {
            case UPLOADED -> 0;
            case QUEUED -> 1;
            case PARSING -> 2;
            case CHUNKING -> 3;
            case EMBEDDING -> 4;
            case INDEXING -> 5;
            case READY -> 6;
            case FAILED -> 6;
            case DELETING -> 7;
            case DELETED -> 8;
        };
    }

    private static String stringValue(Object value, String fallback) {
        return value instanceof String text && !text.isBlank() ? text : fallback;
    }

    private static Long longValue(Object value) {
        if (value instanceof Number number) {
            return number.longValue();
        }
        if (value instanceof String text && !text.isBlank()) {
            try {
                return Long.parseLong(text);
            } catch (NumberFormatException ignored) {
                return null;
            }
        }
        return null;
    }

    private static int intValue(Object value) {
        if (value instanceof Number number) {
            return number.intValue();
        }
        if (value instanceof String text && !text.isBlank()) {
            try {
                return Integer.parseInt(text);
            } catch (NumberFormatException ignored) {
                return 0;
            }
        }
        return 0;
    }

    private static Integer nullableInt(Object value) {
        if (value instanceof Number number) {
            return number.intValue();
        }
        if (value instanceof String text && !text.isBlank()) {
            try {
                return Integer.parseInt(text);
            } catch (NumberFormatException ignored) {
                return null;
            }
        }
        return null;
    }
}
