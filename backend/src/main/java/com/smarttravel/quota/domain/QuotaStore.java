package com.smarttravel.quota.domain;

public interface QuotaStore {

    enum AcquireResult {
        ACQUIRED,
        CONCURRENT,
        EXCEEDED
    }

    AcquireResult tryAcquire(String userId, String requestId, long limit, boolean unlimited);

    long settle(String userId, String requestId, long actualTokens);

    long used(String userId);
}
