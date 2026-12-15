package com.smarttravel.chat.domain;

import java.util.Map;
import java.util.Objects;

public record AgentTool(String name, String description, String inputSchema, ToolHandler handler) {

    public AgentTool {
        Objects.requireNonNull(name, "name");
        Objects.requireNonNull(description, "description");
        Objects.requireNonNull(inputSchema, "inputSchema");
        Objects.requireNonNull(handler, "handler");
    }

    public String call(String input) {
        return handler.call(input, Map.of());
    }

    @FunctionalInterface
    public interface ToolHandler {
        String call(String input, Map<String, Object> context);
    }
}
