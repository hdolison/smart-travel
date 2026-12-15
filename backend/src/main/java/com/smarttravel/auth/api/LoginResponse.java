package com.smarttravel.auth.api;

import com.smarttravel.quota.domain.QuotaSnapshot;

public record LoginResponse(String token, long expiresIn, String userId, QuotaSnapshot quota,
                            AuthFeatures features) {
}
