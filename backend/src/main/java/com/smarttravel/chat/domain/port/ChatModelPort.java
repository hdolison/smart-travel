package com.smarttravel.chat.domain.port;

import com.smarttravel.chat.domain.AgentTool;
import com.smarttravel.chat.domain.ChatEventSink;
import com.smarttravel.chat.domain.ChatMessageView;
import reactor.core.publisher.Mono;

import java.util.List;

public interface ChatModelPort {

    Mono<Void> stream(ChatCommand command, ChatEventSink sink);

    record ChatCommand(String model, double temperature, int maxTokens, boolean thinking,
                       String systemPrompt, List<ChatMessageView> history, String userMessage,
                       List<AgentTool> tools) {

        public ChatCommand withThinking(boolean value) {
            return new ChatCommand(model, temperature, maxTokens, value,
                    systemPrompt, history, userMessage, tools);
        }
    }
}
