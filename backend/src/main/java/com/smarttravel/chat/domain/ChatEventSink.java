package com.smarttravel.chat.domain;

@FunctionalInterface
public interface ChatEventSink {
    void emit(ChatEvent event);

    default boolean cancelled() {
        return false;
    }
}
