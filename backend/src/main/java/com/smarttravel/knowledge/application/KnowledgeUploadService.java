package com.smarttravel.knowledge.application;

import com.smarttravel.config.AppProperties;
import com.smarttravel.knowledge.domain.DocumentStatus;
import com.smarttravel.knowledge.domain.KnowledgeDocument;
import com.smarttravel.knowledge.domain.KnowledgeStorePort;
import com.smarttravel.knowledge.infrastructure.RabbitKnowledgePublisher;
import com.smarttravel.knowledge.infrastructure.RabbitKnowledgePublisher.KnowledgeQueueException;
import com.smarttravel.shared.api.TraceIdFilter;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.HexFormat;
import java.util.Locale;
import java.util.Set;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

@Service
public class KnowledgeUploadService {

    private static final Logger log = LoggerFactory.getLogger(KnowledgeUploadService.class);
    private static final long MAX_OFFICE_ENTRIES = 10_000;

    private final KnowledgeStorePort store;
    private final com.smarttravel.knowledge.domain.ObjectStoragePort storage;
    private final RabbitKnowledgePublisher publisher;
    private final AppProperties properties;
    private final com.smarttravel.quota.application.QuotaService quotaService;

    public KnowledgeUploadService(KnowledgeStorePort store,
                                  com.smarttravel.knowledge.domain.ObjectStoragePort storage,
                                  RabbitKnowledgePublisher publisher,
                                  AppProperties properties,
                                  com.smarttravel.quota.application.QuotaService quotaService) {
        this.store = store;
        this.storage = storage;
        this.publisher = publisher;
        this.properties = properties;
        this.quotaService = quotaService;
    }

    public KnowledgeDocument upload(String userId, MultipartFile file) {
        requireEnabled();
        AppProperties.Knowledge config = properties.getKnowledge();
        if (file == null || file.isEmpty()) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR, "请选择要上传的文件");
        }
        if (file.getSize() > config.getMaxFileBytes()) {
            throw new DomainException(ErrorCode.PAYLOAD_TOO_LARGE,
                    "单个文件不能超过 " + formatMb(config.getMaxFileBytes()));
        }
        String fileName = safeFileName(file.getOriginalFilename());
        String ext = extension(fileName);
        Set<String> allowed = Arrays.stream(config.getAllowedExtensions().split(","))
                .map(value -> value.trim().toLowerCase(Locale.ROOT))
                .filter(value -> !value.isEmpty())
                .collect(java.util.stream.Collectors.toSet());
        if (!allowed.contains(ext)) {
            throw new DomainException(ErrorCode.UNSUPPORTED_FORMAT,
                    "暂不支持 ." + ext + " 文件");
        }

        var base = store.ensureBase(userId);
        if (store.countDocuments(userId) >= config.getMaxDocumentsPerUser()) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR,
                    "文档数量已达上限（" + config.getMaxDocumentsPerUser() + "）");
        }
        if (!quotaService.isUnlimited(userId)) {
            long used = store.sumFileBytes(userId);
            if (used + file.getSize() > config.getMaxTotalBytes()) {
                throw new DomainException(ErrorCode.VALIDATION_ERROR,
                        "累计上传额度不足：上限 " + formatMb(config.getMaxTotalBytes())
                                + "，已用 " + formatMb(used));
            }
        }

        Path temp = null;
        KnowledgeDocument document = null;
        String objectKey = null;
        String traceId = MDC.get(TraceIdFilter.MDC_KEY);
        try {
            temp = Files.createTempFile("knowledge-upload-", "." + ext);
            String sha256 = copyAndDigest(file, temp);
            validateMagic(temp, ext);
            var duplicate = store.findBySha(base.id(), sha256);
            if (duplicate.isPresent()) {
                throw new DomainException(ErrorCode.CONFLICT,
                        "相同内容的文档已存在（ID: " + duplicate.get().id() + "）");
            }

            document = store.createDraft(userId, base.id(), fileName, ext,
                    contentType(file.getContentType(), ext), file.getSize(), sha256);
            objectKey = "doc/" + document.id() + "/source/" + sha256.substring(0, 16) + "." + ext;
            store.setObjectKey(document.id(), objectKey);
            storage.put(objectKey, temp, document.mimeType());

            appendEvent(document, "UPLOADED", "OK", 0, "文件已保存到对象存储", traceId);
            publisher.publishParse(refresh(document), 0, traceId);
            store.markQueued(document.id(), LocalDateTime.now());
            appendEvent(document, "QUEUED", "OK", 0, "已提交解析任务", traceId);
            return store.findOwned(document.id(), userId).orElse(document);
        } catch (DomainException ex) {
            throw ex;
        } catch (KnowledgeQueueException ex) {
            if (document != null) {
                store.markFailed(document.id(), "QUEUE_UNAVAILABLE", ex.getMessage());
                appendEvent(document, "QUEUED", "FAILED", 0, ex.getMessage(), traceId);
            }
            throw new DomainException(ErrorCode.DEPENDENCY_UNAVAILABLE, "任务队列暂时不可用，请稍后重试");
        } catch (Exception ex) {
            log.warn("Knowledge upload failed for user {}", userId, ex);
            if (document != null) {
                store.markFailed(document.id(), "UPLOAD_FAILED", "文件保存失败");
                appendEvent(document, "UPLOADED", "FAILED", 0, "文件保存失败", traceId);
            }
            if (objectKey != null) {
                try {
                    storage.delete(objectKey);
                } catch (Exception ignored) {
                    // best-effort cleanup
                }
            }
            throw new DomainException(ErrorCode.DEPENDENCY_UNAVAILABLE, "文件保存失败，请稍后重试");
        } finally {
            if (temp != null) {
                try {
                    Files.deleteIfExists(temp);
                } catch (IOException ignored) {
                    // temp cleanup
                }
            }
        }
    }

    private KnowledgeDocument refresh(KnowledgeDocument document) {
        return store.findById(document.id()).orElse(document);
    }

    private void appendEvent(KnowledgeDocument document, String stage, String status,
                             int attempt, String message, String traceId) {
        store.appendEvent(new com.smarttravel.knowledge.domain.KnowledgeEvent(
                "doc:" + document.id() + ":" + stage + ":" + attempt,
                document.id(), document.kbId(), document.userId(), stage, status, attempt,
                message, null, traceId, LocalDateTime.now()));
    }

    private void requireEnabled() {
        if (!properties.getKnowledge().isEnabled()) {
            throw new DomainException(ErrorCode.KNOWLEDGE_DISABLED, "知识库功能未开启");
        }
    }

    private static String formatMb(long bytes) {
        return String.format(Locale.ROOT, "%.1f MB", bytes / 1024.0 / 1024.0);
    }

    private static String copyAndDigest(MultipartFile file, Path target) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream raw = file.getInputStream();
             DigestInputStream input = new DigestInputStream(raw, digest)) {
            Files.copy(input, target, java.nio.file.StandardCopyOption.REPLACE_EXISTING);
        }
        return HexFormat.of().formatHex(digest.digest());
    }

    private static void validateMagic(Path file, String ext) {
        try {
            switch (ext) {
                case "pdf" -> requirePrefix(file, new byte[]{'%', 'P', 'D', 'F', '-'});
                case "png" -> requirePrefix(file, new byte[]{(byte) 0x89, 'P', 'N', 'G'});
                case "jpg", "jpeg" -> requirePrefix(file, new byte[]{(byte) 0xFF, (byte) 0xD8, (byte) 0xFF});
                case "gif" -> requirePrefix(file, new byte[]{'G', 'I', 'F', '8'});
                case "webp" -> requireWebp(file);
                case "docx" -> requireOffice(file, "word/");
                case "xlsx" -> requireOffice(file, "xl/");
                case "pptx" -> requireOffice(file, "ppt/");
                case "txt", "md" -> requireText(file);
                default -> throw unsupported(ext);
            }
        } catch (DomainException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new DomainException(ErrorCode.VALIDATION_ERROR, "文件内容无法识别");
        }
    }

    private static void requirePrefix(Path file, byte[] prefix) throws IOException {
        try (InputStream input = Files.newInputStream(file)) {
            byte[] actual = input.readNBytes(prefix.length);
            if (!Arrays.equals(actual, prefix)) {
                throw new DomainException(ErrorCode.UNSUPPORTED_FORMAT, "文件内容与扩展名不匹配");
            }
        }
    }

    private static void requireWebp(Path file) throws IOException {
        try (InputStream input = Files.newInputStream(file)) {
            byte[] header = input.readNBytes(12);
            if (header.length < 12 || header[0] != 'R' || header[1] != 'I' || header[2] != 'F'
                    || header[3] != 'F' || header[8] != 'W' || header[9] != 'E'
                    || header[10] != 'B' || header[11] != 'P') {
                throw new DomainException(ErrorCode.UNSUPPORTED_FORMAT, "文件内容与扩展名不匹配");
            }
        }
    }

    private static void requireOffice(Path file, String folderPrefix) throws IOException {
        try (ZipFile zip = new ZipFile(file.toFile())) {
            boolean contentTypes = false;
            boolean folder = false;
            long count = 0;
            var entries = zip.entries();
            while (entries.hasMoreElements()) {
                ZipEntry entry = entries.nextElement();
                if (++count > MAX_OFFICE_ENTRIES) {
                    throw new DomainException(ErrorCode.VALIDATION_ERROR, "Office 文件条目过多");
                }
                String name = entry.getName();
                if ("[Content_Types].xml".equals(name)) {
                    contentTypes = true;
                }
                if (name.startsWith(folderPrefix)) {
                    folder = true;
                }
            }
            if (!contentTypes || !folder) {
                throw new DomainException(ErrorCode.UNSUPPORTED_FORMAT, "文件内容与 Office 类型不匹配");
            }
        }
    }

    private static void requireText(Path file) throws IOException {
        try (InputStream input = Files.newInputStream(file)) {
            byte[] sample = input.readNBytes(8192);
            for (byte value : sample) {
                if (value == 0) {
                    throw new DomainException(ErrorCode.UNSUPPORTED_FORMAT, "文本文件包含二进制内容");
                }
            }
        }
    }

    private static DomainException unsupported(String ext) {
        return new DomainException(ErrorCode.UNSUPPORTED_FORMAT, "暂不支持 ." + ext + " 文件");
    }

    private static String safeFileName(String original) {
        String name = original == null ? "" : original.replace('\\', '/');
        int slash = name.lastIndexOf('/');
        if (slash >= 0) {
            name = name.substring(slash + 1);
        }
        name = name.trim();
        if (name.isEmpty()) {
            name = "document";
        }
        return name.length() <= 255 ? name : name.substring(0, 255);
    }

    private static String extension(String fileName) {
        int dot = fileName.lastIndexOf('.');
        if (dot < 0 || dot == fileName.length() - 1) {
            throw new DomainException(ErrorCode.UNSUPPORTED_FORMAT, "文件缺少扩展名");
        }
        return fileName.substring(dot + 1).toLowerCase(Locale.ROOT);
    }

    private static String contentType(String provided, String ext) {
        if (provided != null && !provided.isBlank() && !"application/octet-stream".equals(provided)) {
            return provided;
        }
        return switch (ext) {
            case "pdf" -> "application/pdf";
            case "png" -> "image/png";
            case "jpg", "jpeg" -> "image/jpeg";
            case "gif" -> "image/gif";
            case "webp" -> "image/webp";
            case "md" -> "text/markdown";
            case "txt" -> "text/plain";
            case "docx" -> "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
            case "xlsx" -> "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
            case "pptx" -> "application/vnd.openxmlformats-officedocument.presentationml.presentation";
            default -> "application/octet-stream";
        };
    }
}
