package com.smarttravel.quota.application;

import com.smarttravel.config.AppProperties;
import com.smarttravel.quota.domain.QuotaSnapshot;
import com.smarttravel.quota.domain.QuotaStore;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import org.springframework.stereotype.Service;

import java.util.Set;
import java.util.stream.Collectors;

@Service
public class QuotaService {

    private final QuotaStore store;
    private final AppProperties properties;

    public QuotaService(QuotaStore store, AppProperties properties) {
        this.store = store;
        this.properties = properties;
    }

    public QuotaSnapshot acquire(String userId, String requestId) {
        boolean unlimited = isUnlimited(userId);
        long limit = limit();
        QuotaStore.AcquireResult result = store.tryAcquire(userId, requestId, limit, unlimited);
        if (result == QuotaStore.AcquireResult.CONCURRENT) {
            throw new DomainException(ErrorCode.CONCURRENT_REQUEST,
                    "该用户已有生成中的请求，请等待完成或稍后重试");
        }
        if (result == QuotaStore.AcquireResult.EXCEEDED) {
            throw new DomainException(ErrorCode.QUOTA_EXCEEDED,
                    "当前用户累计 tokens 已超过配置额度");
        }
        return snapshot(userId);
    }

    public QuotaSnapshot settle(String userId, String requestId, long actualTokens) {
        store.settle(userId, requestId, actualTokens);
        return snapshot(userId);
    }

    public QuotaSnapshot snapshot(String userId) {
        long used = store.used(userId);
        if (isUnlimited(userId)) {
            return QuotaSnapshot.unlimited(userId, used);
        }
        long limit = limit();
        return new QuotaSnapshot(userId, used, limit, Math.max(0, limit - used), false, false);
    }

    public boolean isUnlimited(String userId) {
        return whitelist().contains(userId);
    }

    public long limit() {
        long configured = properties.getQuota().getDefaultLimit();
        return configured > 0 ? configured : 1_000_000L;
    }

    private Set<String> whitelist() {
        return properties.getQuota().getUnlimitedUserIds().stream()
                .filter(value -> value != null && !value.isBlank())
                .map(String::trim)
                .collect(Collectors.toUnmodifiableSet());
    }
}
