package com.smarttravel.auth.infrastructure;

import com.smarttravel.auth.domain.RateLimiter;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.List;

@Component
public class RedisRateLimiter implements RateLimiter {

    private static final DefaultRedisScript<Long> SCRIPT = new DefaultRedisScript<>("""
            local current = redis.call('INCR', KEYS[1])
            if current == 1 then
              redis.call('PEXPIRE', KEYS[1], ARGV[1])
            end
            return current
            """, Long.class);

    private final StringRedisTemplate redis;

    public RedisRateLimiter(StringRedisTemplate redis) {
        this.redis = redis;
    }

    @Override
    public boolean tryAcquire(String bucket, String subject, int limitPerMinute) {
        String key = "st:rl:" + bucket + ":" + subject;
        Long count = redis.execute(SCRIPT, List.of(key), String.valueOf(Duration.ofMinutes(1).toMillis()));
        return count != null && count <= limitPerMinute;
    }
}
