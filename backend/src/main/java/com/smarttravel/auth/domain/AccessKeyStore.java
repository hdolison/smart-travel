package com.smarttravel.auth.domain;

import java.util.Optional;

public interface AccessKeyStore {

    Optional<String> current();

    void set(String accessKey);

    long nextVersion();

    long version();
}
