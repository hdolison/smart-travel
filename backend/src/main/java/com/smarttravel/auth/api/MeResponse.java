package com.smarttravel.auth.api;

import com.smarttravel.quota.domain.QuotaSnapshot;

public record MeResponse(String userId, QuotaSnapshot quota, AuthFeatures features, boolean onboardingSeen) {
}
