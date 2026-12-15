package com.smarttravel.chat.api;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.util.List;

public record ChatRequest(Long conversationId,
                          @NotNull @Size(max = 4) List<@NotBlank String> modes,
                          @NotBlank @Size(max = 4000) String message,
                          TripPlan plan) {

    public ChatRequest {
        modes = modes == null ? List.of() : List.copyOf(modes);
    }
}
