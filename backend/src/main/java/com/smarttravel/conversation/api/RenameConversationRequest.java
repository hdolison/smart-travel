package com.smarttravel.conversation.api;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record RenameConversationRequest(
        @NotBlank(message = "对话名称不能为空")
        @Size(max = 60, message = "对话名称最多60个字符")
        String title) {
}
