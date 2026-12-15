package com.smarttravel.knowledge.domain;

import java.io.InputStream;
import java.nio.file.Path;

public interface ObjectStoragePort {

    void put(String objectKey, Path file, String contentType);

    InputStream get(String objectKey);

    void delete(String objectKey);
}
