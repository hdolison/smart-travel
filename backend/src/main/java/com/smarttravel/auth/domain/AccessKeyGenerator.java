package com.smarttravel.auth.domain;

import java.security.SecureRandom;
import java.util.Base64;

public final class AccessKeyGenerator {

    private static final SecureRandom RANDOM = new SecureRandom();

    private AccessKeyGenerator() {
    }

    public static String generate() {
        byte[] bytes = new byte[32];
        RANDOM.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }
}
