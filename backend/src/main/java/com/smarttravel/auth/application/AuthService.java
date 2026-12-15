package com.smarttravel.auth.application;

import com.smarttravel.auth.api.LoginResponse;
import com.smarttravel.auth.api.MeResponse;
import com.smarttravel.auth.api.RotateKeyResponse;
import com.smarttravel.auth.domain.AccessKeyStore;
import com.smarttravel.auth.domain.RateLimiter;
import com.smarttravel.auth.domain.UserAccountStore;
import com.smarttravel.config.AppProperties;
import com.smarttravel.quota.application.QuotaService;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import com.smarttravel.shared.security.JwtTokenService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.util.Arrays;
import java.util.Set;
import java.util.stream.Collectors;

@Service
public class AuthService {

    private static final Logger log = LoggerFactory.getLogger(AuthService.class);

    private final AccessKeyStore accessKeyStore;
    private final JwtTokenService jwtTokenService;
    private final RateLimiter rateLimiter;
    private final UserAccountStore userAccountStore;
    private final QuotaService quotaService;
    private final AppProperties properties;

    public AuthService(AccessKeyStore accessKeyStore,
                       JwtTokenService jwtTokenService,
                       RateLimiter rateLimiter,
                       UserAccountStore userAccountStore,
                       QuotaService quotaService,
                       AppProperties properties) {
        this.accessKeyStore = accessKeyStore;
        this.jwtTokenService = jwtTokenService;
        this.rateLimiter = rateLimiter;
        this.userAccountStore = userAccountStore;
        this.quotaService = quotaService;
        this.properties = properties;
    }

    @Transactional
    public LoginResponse login(String userId, String secret, String ip) {
        int limit = properties.getSecurity().getLoginRateLimitPerMinute();
        if (!rateLimiter.tryAcquire("login", ip, limit)) {
            throw new DomainException(ErrorCode.RATE_LIMITED, "登录尝试过于频繁，请 1 分钟后再试");
        }

        String expected = accessKeyStore.current()
                .orElseThrow(() -> new DomainException(ErrorCode.INVALID_CREDENTIALS));
        if (!constantTimeEquals(expected, secret)) {
            throw new DomainException(ErrorCode.INVALID_CREDENTIALS);
        }

        userAccountStore.upsertLogin(userId, userId);
        JwtTokenService.IssuedToken issued = jwtTokenService.issue(userId);
        return new LoginResponse(issued.token(), issued.expiresInSeconds(), userId,
                quotaService.snapshot(userId), features());
    }

    public MeResponse me(String userId) {
        return new MeResponse(userId, quotaService.snapshot(userId), features(),
                userAccountStore.onboardingSeen(userId));
    }

    public void completeOnboarding(String userId) {
        userAccountStore.markOnboardingSeen(userId);
    }

    private com.smarttravel.auth.api.AuthFeatures features() {
        return new com.smarttravel.auth.api.AuthFeatures(properties.getKnowledge().isEnabled());
    }

    public RotateKeyResponse rotate(String newKey, String ip) {
        int limit = properties.getSecurity().getRotateRateLimitPerMinute();
        if (!rateLimiter.tryAcquire("rotate", ip, limit)) {
            throw new DomainException(ErrorCode.RATE_LIMITED, "密钥轮换过于频繁");
        }

        Set<String> allowedIps = Arrays.stream(properties.getSecurity().getRotateAllowedIps().split(","))
                .map(String::trim)
                .filter(value -> !value.isEmpty())
                .collect(Collectors.toUnmodifiableSet());
        if (!allowedIps.isEmpty() && !allowedIps.contains(ip)) {
            log.warn("Rejected access-key rotation from {}", ip);
            throw new DomainException(ErrorCode.FORBIDDEN, "当前 IP 不允许轮换密钥");
        }

        accessKeyStore.set(newKey);
        long version = accessKeyStore.nextVersion();
        log.warn("Access key rotated from {}; new version {}", ip, version);
        return new RotateKeyResponse(newKey, version, Instant.now());
    }

    private static boolean constantTimeEquals(String expected, String provided) {
        if (provided == null) {
            return false;
        }
        return MessageDigest.isEqual(
                expected.getBytes(StandardCharsets.UTF_8),
                provided.getBytes(StandardCharsets.UTF_8));
    }
}
