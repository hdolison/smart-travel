package com.smarttravel.auth.api;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

public record LoginRequest(
        @NotBlank(message = "用户ID不能为空")
        @Pattern(regexp = "^[A-Za-z0-9_-]{2,32}$", message = "用户ID只能包含字母、数字、下划线、短横线，长度 2-32")
        String userId,
        @NotBlank(message = "访问密钥不能为空")
        String secret
) {
}
