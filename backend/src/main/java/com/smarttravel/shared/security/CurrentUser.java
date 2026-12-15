package com.smarttravel.shared.security;

import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;

public final class CurrentUser {

    private CurrentUser() {
    }

    public static String requireUserId() {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null || !authentication.isAuthenticated()
                || !(authentication.getPrincipal() instanceof String userId)
                || "anonymousUser".equals(userId)) {
            throw new DomainException(ErrorCode.TOKEN_INVALID, "请先登录");
        }
        return userId;
    }
}
