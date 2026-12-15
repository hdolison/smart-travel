package com.smarttravel.knowledge.infrastructure;

import com.smarttravel.config.AppProperties;
import com.smarttravel.knowledge.domain.ObjectStoragePort;
import io.minio.GetObjectArgs;
import io.minio.MinioClient;
import io.minio.PutObjectArgs;
import io.minio.RemoveObjectArgs;
import org.springframework.stereotype.Component;

import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;

@Component
public class MinioObjectStorageAdapter implements ObjectStoragePort {

    private final MinioClient client;
    private final String bucket;

    public MinioObjectStorageAdapter(AppProperties properties) {
        AppProperties.Knowledge config = properties.getKnowledge();
        this.client = MinioClient.builder()
                .endpoint(config.getMinioEndpoint())
                .credentials(config.getMinioAccessKey(), config.getMinioSecretKey())
                .build();
        this.bucket = config.getMinioBucket();
    }

    @Override
    public void put(String objectKey, Path file, String contentType) {
        try (InputStream input = Files.newInputStream(file)) {
            client.putObject(PutObjectArgs.builder()
                    .bucket(bucket)
                    .object(objectKey)
                    .stream(input, Files.size(file), -1)
                    .contentType(contentType)
                    .build());
        } catch (Exception ex) {
            throw new ObjectStorageException("上传对象存储失败", ex);
        }
    }

    @Override
    public InputStream get(String objectKey) {
        try {
            return client.getObject(GetObjectArgs.builder()
                    .bucket(bucket)
                    .object(objectKey)
                    .build());
        } catch (Exception ex) {
            throw new ObjectStorageException("读取对象存储失败", ex);
        }
    }

    @Override
    public void delete(String objectKey) {
        if (objectKey == null || objectKey.isBlank()) {
            return;
        }
        try {
            client.removeObject(RemoveObjectArgs.builder()
                    .bucket(bucket)
                    .object(objectKey)
                    .build());
        } catch (Exception ex) {
            throw new ObjectStorageException("删除对象存储失败", ex);
        }
    }

    public static class ObjectStorageException extends RuntimeException {
        public ObjectStorageException(String message, Throwable cause) {
            super(message, cause);
        }
    }
}
