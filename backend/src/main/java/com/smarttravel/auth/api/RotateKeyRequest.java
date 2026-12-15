package com.smarttravel.auth.api;

import jakarta.validation.constraints.NotBlank;

public record RotateKeyRequest(
        @NotBlank(message = "访问密钥不能为空")
        String accessKey
) {
}
