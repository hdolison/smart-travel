package com.smarttravel.auth.domain;

public interface RateLimiter {

    boolean tryAcquire(String bucket, String subject, int limitPerMinute);
}
