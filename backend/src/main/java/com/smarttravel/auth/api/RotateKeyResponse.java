package com.smarttravel.auth.api;

import java.time.Instant;

public record RotateKeyResponse(String accessKey, long version, Instant rotatedAt) {
}
