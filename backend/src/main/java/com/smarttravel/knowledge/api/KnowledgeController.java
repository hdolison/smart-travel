package com.smarttravel.knowledge.api;

import com.smarttravel.knowledge.application.KnowledgeDocumentService;
import com.smarttravel.knowledge.application.KnowledgeUploadService;
import com.smarttravel.knowledge.domain.KnowledgeAsset;
import com.smarttravel.knowledge.domain.KnowledgeDocument;
import com.smarttravel.knowledge.domain.KnowledgeEvent;
import com.smarttravel.knowledge.domain.KnowledgeHistoryDocument;
import com.smarttravel.shared.api.PageResponse;
import com.smarttravel.shared.security.CurrentUser;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;

import java.io.InputStream;

@RestController
@RequestMapping("/api/v1/knowledge")
public class KnowledgeController {

    private final KnowledgeDocumentService documentService;
    private final KnowledgeUploadService uploadService;

    public KnowledgeController(KnowledgeDocumentService documentService,
                               KnowledgeUploadService uploadService) {
        this.documentService = documentService;
        this.uploadService = uploadService;
    }

    @GetMapping
    public KnowledgeBaseView base() {
        var info = documentService.base(CurrentUser.requireUserId());
        return new KnowledgeBaseView(info.id(), info.name(), info.documentCount(),
                info.maxDocuments(), info.maxFileBytes(), info.usedBytes(),
                info.maxTotalBytes(), info.unlimited());
    }

    @GetMapping("/documents")
    public PageResponse<KnowledgeDocumentDto> documents(@RequestParam(defaultValue = "1") int page,
                                                        @RequestParam(defaultValue = "20") int size,
                                                        @RequestParam(required = false) String status,
                                                        @RequestParam(required = false) String keyword) {
        PageResponse<KnowledgeDocument> result = documentService.documents(
                CurrentUser.requireUserId(), status, keyword, page, size);
        return PageResponse.of(result.page(), result.size(), result.total(),
                result.items().stream().map(KnowledgeDocumentDto::from).toList());
    }

    @PostMapping("/documents")
    public ResponseEntity<KnowledgeDocumentDto> upload(@RequestParam("file") MultipartFile file) {
        KnowledgeDocument document = uploadService.upload(CurrentUser.requireUserId(), file);
        return ResponseEntity.status(HttpStatus.CREATED)
                .body(KnowledgeDocumentDto.from(document));
    }

    @DeleteMapping("/documents/{id}")
    public ResponseEntity<KnowledgeDocumentDto> delete(@PathVariable Long id) {
        KnowledgeDocument document = documentService.delete(id, CurrentUser.requireUserId());
        return ResponseEntity.status(HttpStatus.ACCEPTED)
                .body(KnowledgeDocumentDto.from(document));
    }

    @PostMapping("/documents/{id}/retry")
    public KnowledgeDocumentDto retry(@PathVariable Long id) {
        return KnowledgeDocumentDto.from(documentService.retry(id, CurrentUser.requireUserId()));
    }

    @GetMapping("/documents/{id}/events")
    public PageResponse<KnowledgeEventDto> events(@PathVariable Long id,
                                                  @RequestParam(defaultValue = "1") int page,
                                                  @RequestParam(defaultValue = "50") int size) {
        PageResponse<KnowledgeEvent> result = documentService.events(
                id, CurrentUser.requireUserId(), page, size);
        return PageResponse.of(result.page(), result.size(), result.total(),
                result.items().stream().map(event -> KnowledgeEventDto.from(event, null)).toList());
    }

    @GetMapping("/upload-history")
    public PageResponse<KnowledgeEventDto> history(@RequestParam(defaultValue = "mine") String scope,
                                                   @RequestParam(required = false) String userId,
                                                   @RequestParam(required = false) Long documentId,
                                                   @RequestParam(required = false) String stage,
                                                   @RequestParam(required = false) String status,
                                                   @RequestParam(defaultValue = "1") int page,
                                                   @RequestParam(defaultValue = "50") int size) {
        PageResponse<KnowledgeEvent> result = documentService.history(
                CurrentUser.requireUserId(), scope, userId, documentId, stage, status, page, size);
        var fileNames = documentService.fileNames(result.items().stream()
                .map(KnowledgeEvent::documentId)
                .distinct()
                .toList());
        return PageResponse.of(result.page(), result.size(), result.total(),
                result.items().stream()
                        .map(event -> KnowledgeEventDto.from(event, fileNames.get(event.documentId())))
                        .toList());
    }

    @GetMapping("/upload-history/documents")
    public PageResponse<KnowledgeHistoryDocumentDto> historyDocuments(
            @RequestParam(defaultValue = "mine") String scope,
            @RequestParam(required = false) String userId,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int size) {
        PageResponse<KnowledgeHistoryDocument> result = documentService.historyDocuments(
                CurrentUser.requireUserId(), scope, userId, page, Math.min(size, 50));
        return PageResponse.of(result.page(), result.size(), result.total(),
                result.items().stream().map(KnowledgeHistoryDocumentDto::from).toList());
    }

    @GetMapping("/images/{imageId}")
    public ResponseEntity<StreamingResponseBody> image(@PathVariable Long imageId) {
        KnowledgeAsset asset = documentService.asset(imageId, CurrentUser.requireUserId());
        MediaType type;
        try {
            type = MediaType.parseMediaType(asset.mimeType());
        } catch (Exception ex) {
            type = MediaType.APPLICATION_OCTET_STREAM;
        }
        StreamingResponseBody body = output -> {
            try (InputStream input = documentService.imageStream(asset)) {
                input.transferTo(output);
            }
        };
        return ResponseEntity.ok()
                .contentType(type)
                .contentLength(asset.fileSize())
                .header(HttpHeaders.CACHE_CONTROL, "private, max-age=600")
                .body(body);
    }
}
