package com.smarttravel.quota.domain;

public record QuotaSnapshot(String userId, long used, long limit, long remaining,
                            boolean whitelisted, boolean unlimited) {

    public static QuotaSnapshot unlimited(String userId, long used) {
        return new QuotaSnapshot(userId, used, 0, -1, true, true);
    }
}
