package com.smarttravel.chat.application;

import com.smarttravel.chat.domain.ChatMode;

import java.util.List;
import java.util.Set;

public record ModePlan(List<ChatMode> modes, Set<String> toolNames, boolean thinking,
                       String model, String systemPrompt, boolean searchFallback,
                       boolean travelKitAvailable, boolean knowledgeAvailable) {
}
