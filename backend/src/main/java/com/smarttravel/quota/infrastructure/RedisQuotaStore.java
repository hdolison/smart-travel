package com.smarttravel.quota.infrastructure;

import com.smarttravel.quota.domain.QuotaStore;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

import java.util.List;

@Component
public class RedisQuotaStore implements QuotaStore {

    private static final long INFLIGHT_TTL_MS = 10 * 60 * 1000L;

    private static final DefaultRedisScript<Long> ACQUIRE = new DefaultRedisScript<>("""
            if redis.call('EXISTS', KEYS[2]) == 1 then
              return 2
            end
            local used = tonumber(redis.call('GET', KEYS[1]) or '0')
            if ARGV[1] == '0' and used >= tonumber(ARGV[2]) then
              return 1
            end
            redis.call('SET', KEYS[2], ARGV[3], 'PX', ARGV[4])
            return 0
            """, Long.class);

    private static final DefaultRedisScript<Long> SETTLE = new DefaultRedisScript<>("""
            local current = redis.call('GET', KEYS[2])
            if current == ARGV[1] then
              local used = redis.call('INCRBY', KEYS[1], tonumber(ARGV[2]))
              redis.call('DEL', KEYS[2])
              return used
            end
            return tonumber(redis.call('GET', KEYS[1]) or '0')
            """, Long.class);

    private final StringRedisTemplate redis;

    public RedisQuotaStore(StringRedisTemplate redis) {
        this.redis = redis;
    }

    @Override
    public AcquireResult tryAcquire(String userId, String requestId, long limit, boolean unlimited) {
        Long result = redis.execute(ACQUIRE,
                List.of(usedKey(userId), inflightKey(userId)),
                unlimited ? "1" : "0",
                String.valueOf(limit),
                requestId,
                String.valueOf(INFLIGHT_TTL_MS));
        if (result == null) {
            return AcquireResult.CONCURRENT;
        }
        return switch (result.intValue()) {
            case 0 -> AcquireResult.ACQUIRED;
            case 1 -> AcquireResult.EXCEEDED;
            default -> AcquireResult.CONCURRENT;
        };
    }

    @Override
    public long settle(String userId, String requestId, long actualTokens) {
        Long result = redis.execute(SETTLE,
                List.of(usedKey(userId), inflightKey(userId)),
                requestId,
                String.valueOf(Math.max(0, actualTokens)));
        return result == null ? 0 : result;
    }

    @Override
    public long used(String userId) {
        String value = redis.opsForValue().get(usedKey(userId));
        if (value == null) {
            return 0;
        }
        try {
            return Long.parseLong(value);
        } catch (NumberFormatException ex) {
            return 0;
        }
    }

    private static String usedKey(String userId) {
        return "st:quota:used:" + userId;
    }

    private static String inflightKey(String userId) {
        return "st:quota:inflight:" + userId;
    }
}
