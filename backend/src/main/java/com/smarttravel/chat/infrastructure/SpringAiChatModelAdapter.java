package com.smarttravel.chat.infrastructure;

import com.smarttravel.chat.application.ThinkingStreamSplitter;
import com.smarttravel.chat.domain.AgentTool;
import com.smarttravel.chat.domain.ChatEvent;
import com.smarttravel.chat.domain.ChatEventSink;
import com.smarttravel.chat.domain.ChatMessageView;
import com.smarttravel.chat.domain.port.ChatModelPort;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.chat.messages.AssistantMessage;
import org.springframework.ai.chat.messages.Message;
import org.springframework.ai.chat.messages.UserMessage;
import org.springframework.ai.chat.metadata.Usage;
import org.springframework.ai.chat.model.ChatModel;
import org.springframework.ai.chat.model.ChatResponse;
import org.springframework.ai.chat.model.ToolContext;
import org.springframework.ai.openai.OpenAiChatOptions;
import org.springframework.ai.tool.ToolCallback;
import org.springframework.ai.tool.definition.ToolDefinition;
import org.springframework.ai.tool.metadata.ToolMetadata;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Mono;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;

@Component
public class SpringAiChatModelAdapter implements ChatModelPort {

    private final ChatClient chatClient;

    public SpringAiChatModelAdapter(ChatModel chatModel) {
        this.chatClient = ChatClient.builder(chatModel).build();
    }

    @Override
    public Mono<Void> stream(ChatCommand command, ChatEventSink sink) {
        return doStream(command, sink)
                .onErrorResume(error -> {
                    if (command.thinking() && thinkingRejected(error)) {
                        return doStream(command.withThinking(false), sink);
                    }
                    return Mono.error(error);
                });
    }

    private Mono<Void> doStream(ChatCommand command, ChatEventSink sink) {
        ThinkingStreamSplitter splitter = new ThinkingStreamSplitter();
        AtomicReference<Usage> usageRef = new AtomicReference<>();
        AtomicReference<String> finishReason = new AtomicReference<>("stop");

        OpenAiChatOptions.Builder options = OpenAiChatOptions.builder()
                .model(command.model())
                .temperature(command.temperature())
                .maxTokens(command.maxTokens())
                .streamUsage(true)
                .parallelToolCalls(false);
        if (command.thinking()) {
            options.extraBody(Map.of("enable_thinking", true));
        }

        List<Message> history = new ArrayList<>();
        for (ChatMessageView message : command.history()) {
            if ("assistant".equals(message.role())) {
                history.add(new AssistantMessage(message.content()));
            } else {
                history.add(new UserMessage(message.content()));
            }
        }

        var request = chatClient.prompt()
                .system(command.systemPrompt())
                .messages(history)
                .user(command.userMessage())
                .options(options.build());

        if (!command.tools().isEmpty()) {
            request = request.toolCallbacks(command.tools().stream()
                    .map(SpringAiChatModelAdapter::toCallback)
                    .toList()
                    .toArray(ToolCallback[]::new));
        }

        return request.stream().chatResponse()
                .doOnNext(response -> handle(response, sink, splitter, usageRef, finishReason))
                .doOnComplete(() -> {
                    splitter.finish(sink);
                    Usage usage = usageRef.get();
                    if (usage != null) {
                        int prompt = safe(usage.getPromptTokens());
                        int completion = safe(usage.getCompletionTokens());
                        int total = usage.getTotalTokens() == null ? prompt + completion : safe(usage.getTotalTokens());
                        if (total > 0) {
                            sink.emit(new ChatEvent.Usage(prompt, completion, 0, total, "API"));
                        }
                    }
                    sink.emit(new ChatEvent.Finished(finishReason.get()));
                })
                .then();
    }

    private void handle(ChatResponse response, ChatEventSink sink, ThinkingStreamSplitter splitter,
                        AtomicReference<Usage> usageRef, AtomicReference<String> finishReason) {
        if (response == null) {
            return;
        }
        if (response.getMetadata() != null && response.getMetadata().getUsage() != null) {
            usageRef.set(response.getMetadata().getUsage());
        }
        if (response.getResult() != null && response.getResult().getMetadata() != null) {
            String reason = response.getResult().getMetadata().getFinishReason();
            if (reason != null && !reason.isBlank()) {
                finishReason.set(reason);
            }
        }
        if (response.getResult() == null || response.getResult().getOutput() == null) {
            return;
        }
        var output = response.getResult().getOutput();
        Object reasoning = output.getMetadata() == null ? null : output.getMetadata().get("reasoningContent");
        if (reasoning == null && output.getMetadata() != null) {
            reasoning = output.getMetadata().get("reasoning_content");
        }
        if (reasoning != null && !reasoning.toString().isBlank()) {
            sink.emit(new ChatEvent.Thinking(reasoning.toString()));
        }
        String text = output.getText();
        if (text != null && !text.isEmpty()) {
            splitter.accept(text, sink);
        }
    }

    private static ToolCallback toCallback(AgentTool tool) {
        return new ToolCallback() {
            @Override
            public ToolDefinition getToolDefinition() {
                return ToolDefinition.builder()
                        .name(tool.name())
                        .description(tool.description())
                        .inputSchema(tool.inputSchema())
                        .build();
            }

            @Override
            public ToolMetadata getToolMetadata() {
                return ToolMetadata.builder().build();
            }

            @Override
            public String call(String toolInput) {
                return tool.call(toolInput);
            }

            @Override
            public String call(String toolInput, ToolContext toolContext) {
                Map<String, Object> context = toolContext == null || toolContext.getContext() == null
                        ? Map.of()
                        : toolContext.getContext();
                return tool.handler().call(toolInput, context);
            }
        };
    }

    private static boolean thinkingRejected(Throwable error) {
        Throwable current = error;
        while (current != null) {
            String message = current.getMessage();
            if (message != null && (message.contains("enable_thinking")
                    || message.contains("400")
                    || message.toLowerCase().contains("bad request"))) {
                return true;
            }
            current = current.getCause();
        }
        return false;
    }

    private static int safe(Integer value) {
        return value == null ? 0 : value;
    }
}
