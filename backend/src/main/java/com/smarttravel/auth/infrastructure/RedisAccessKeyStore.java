package com.smarttravel.auth.infrastructure;

import com.smarttravel.auth.domain.AccessKeyGenerator;
import com.smarttravel.auth.domain.AccessKeyStore;
import jakarta.annotation.PostConstruct;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

import java.util.Optional;

@Component
public class RedisAccessKeyStore implements AccessKeyStore {

    private static final Logger log = LoggerFactory.getLogger(RedisAccessKeyStore.class);
    private static final String KEY = "st:auth:access-key";
    private static final String VERSION_KEY = "st:auth:access-key:version";

    private final StringRedisTemplate redis;
    private final String initialAccessKey;

    public RedisAccessKeyStore(StringRedisTemplate redis,
                               @Value("${INITIAL_ACCESS_KEY:}") String initialAccessKey) {
        this.redis = redis;
        this.initialAccessKey = initialAccessKey;
    }

    @PostConstruct
    void initialize() {
        if (Boolean.TRUE.equals(redis.hasKey(KEY))) {
            return;
        }
        String key = initialAccessKey == null || initialAccessKey.isBlank()
                ? AccessKeyGenerator.generate()
                : initialAccessKey.trim();
        redis.opsForValue().set(KEY, key);
        redis.opsForValue().setIfAbsent(VERSION_KEY, "1");
        if (initialAccessKey == null || initialAccessKey.isBlank()) {
            log.warn("INITIAL_ACCESS_KEY 未配置，已生成临时统一访问密钥（仅打印一次）：{}", key);
        }
    }

    @Override
    public Optional<String> current() {
        return Optional.ofNullable(redis.opsForValue().get(KEY));
    }

    @Override
    public void set(String accessKey) {
        redis.opsForValue().set(KEY, accessKey);
    }

    @Override
    public long nextVersion() {
        Long value = redis.opsForValue().increment(VERSION_KEY);
        return value == null ? 1L : value;
    }

    @Override
    public long version() {
        String value = redis.opsForValue().get(VERSION_KEY);
        if (value == null) {
            return 1L;
        }
        try {
            return Long.parseLong(value);
        } catch (NumberFormatException ex) {
            return 1L;
        }
    }
}
