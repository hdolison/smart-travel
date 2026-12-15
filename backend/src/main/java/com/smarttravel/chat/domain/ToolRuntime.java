package com.smarttravel.chat.domain;

public record ToolRuntime(String requestId, String userId, ChatEventSink sink, ToolBudget budget,
                          ToolBudget searchBudget, ToolBudget fetchBudget, int maxResultChars) {
}
