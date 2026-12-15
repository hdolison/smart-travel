package com.smarttravel.conversation.api;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record GroupNameRequest(
        @NotBlank(message = "分组名称不能为空")
        @Size(max = 30, message = "分组名称最多30个字符")
        String name) {
}
