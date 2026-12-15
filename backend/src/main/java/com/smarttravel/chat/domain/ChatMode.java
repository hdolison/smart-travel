package com.smarttravel.chat.domain;

import java.util.Arrays;
import java.util.Optional;

public enum ChatMode {
    DEEP_THINKING,
    SMART_SEARCH,
    SMART_TRAVEL,
    EXPERT_TEAM,
    KNOWLEDGE;

    public static Optional<ChatMode> from(String value) {
        if (value == null) {
            return Optional.empty();
        }
        return Arrays.stream(values())
                .filter(mode -> mode.name().equals(value.trim()))
                .findFirst();
    }
}
