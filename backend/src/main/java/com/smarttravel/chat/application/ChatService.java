package com.smarttravel.chat.application;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.knuddels.jtokkit.Encodings;
import com.knuddels.jtokkit.api.Encoding;
import com.knuddels.jtokkit.api.EncodingType;
import com.smarttravel.chat.api.ChatRequest;
import com.smarttravel.chat.api.TripPlan;
import com.smarttravel.chat.domain.AgentTool;
import com.smarttravel.chat.domain.ChatEvent;
import com.smarttravel.chat.domain.ChatEventSink;
import com.smarttravel.chat.domain.ChatMessageView;
import com.smarttravel.chat.domain.ChatMode;
import com.smarttravel.chat.domain.CitationRef;
import com.smarttravel.chat.domain.ToolBudget;
import com.smarttravel.chat.domain.ToolRuntime;
import com.smarttravel.chat.domain.port.ChatModelPort;
import com.smarttravel.chat.domain.port.ExpertTeamPort;
import com.smarttravel.chat.domain.port.ToolCatalogPort;
import com.smarttravel.config.AppProperties;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import com.smarttravel.conversation.application.ConversationService;
import com.smarttravel.conversation.domain.ConversationRecord;
import com.smarttravel.conversation.domain.MessageRecord;
import com.smarttravel.quota.application.QuotaService;
import com.smarttravel.quota.domain.QuotaSnapshot;
import com.smarttravel.shared.api.TraceIdFilter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.slf4j.MDC;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.IOException;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

@Service
public class ChatService {

    private static final Logger log = LoggerFactory.getLogger(ChatService.class);
    private static final long SSE_TIMEOUT_MS = 300_000L;
    private static final int HISTORY_TOKEN_BUDGET = 6_000;
    private static final int MAX_AGENT_TEXT_CHARS = 16_000;
    private static final Encoding TOKEN_ENCODING =
            Encodings.newDefaultEncodingRegistry().getEncoding(EncodingType.CL100K_BASE);

    private final ModeRouter modeRouter;
    private final ToolCatalogPort toolCatalog;
    private final ChatModelPort chatModel;
    private final ExpertTeamPort expertTeamPort;
    private final QuotaService quotaService;
    private final ConversationService conversationService;
    private final AppProperties properties;
    private final ObjectMapper objectMapper;
    private final ScheduledExecutorService heartbeat =
            Executors.newSingleThreadScheduledExecutor(runnable -> {
                Thread thread = new Thread(runnable, "sse-heartbeat");
                thread.setDaemon(true);
                return thread;
            });

    public ChatService(ModeRouter modeRouter,
                       ToolCatalogPort toolCatalog,
                       ChatModelPort chatModel,
                       ExpertTeamPort expertTeamPort,
                       QuotaService quotaService,
                       ConversationService conversationService,
                       AppProperties properties,
                       ObjectMapper objectMapper) {
        this.modeRouter = modeRouter;
        this.toolCatalog = toolCatalog;
        this.chatModel = chatModel;
        this.expertTeamPort = expertTeamPort;
        this.quotaService = quotaService;
        this.conversationService = conversationService;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    public SseEmitter stream(String userId, ChatRequest request) {
        ModePlan plan = modeRouter.resolve(request.modes());
        if (plan.modes().contains(ChatMode.EXPERT_TEAM) && !expertTeamPort.available()) {
            throw new DomainException(ErrorCode.EXPERT_TEAM_UNAVAILABLE);
        }
        String requestId = UUID.randomUUID().toString().replace("-", "");
        String traceId = MDC.get(TraceIdFilter.MDC_KEY);
        quotaService.acquire(userId, requestId);

        Long conversationId;
        List<ChatMessageView> history;
        MessageRecord assistant;
        try {
            if (request.conversationId() == null) {
                ConversationRecord conversation = conversationService.create(userId,
                        buildTitle(plan, request), modeNames(plan),
                        request.plan() == null ? null : request.plan().city(),
                        request.plan() == null ? null : request.plan().startDate(),
                        request.plan() == null ? null : request.plan().endDate());
                conversationId = conversation.id();
                history = List.of();
            } else {
                conversationId = request.conversationId();
                conversationService.requireOwned(conversationId, userId);
                history = historyViews(conversationService.recentMessages(conversationId, userId, 20));
            }
            conversationService.append(userId, conversationId, request.message(), null, "user",
                    modeNames(plan), null, 0, "OK");
            assistant = conversationService.startAssistant(userId, conversationId, modeNames(plan));
        } catch (RuntimeException ex) {
            quotaService.settle(userId, requestId, 0);
            throw ex;
        }

        SseEmitter emitter = new SseEmitter(SSE_TIMEOUT_MS);
        AtomicBoolean cancelled = new AtomicBoolean(false);
        emitter.onCompletion(() -> cancelled.set(true));
        emitter.onTimeout(() -> {
            cancelled.set(true);
            emitter.complete();
        });
        emitter.onError(error -> cancelled.set(true));

        String modelMessage = modelMessage(plan, request);
        Long assistantId = assistant.id();
        Thread.startVirtualThread(() -> run(userId, requestId, traceId, conversationId, assistantId,
                plan, request, history, modelMessage, emitter, cancelled));
        return emitter;
    }

    private void run(String userId, String requestId, String traceId, Long conversationId,
                     Long assistantId, ModePlan plan, ChatRequest request,
                     List<ChatMessageView> history, String modelMessage,
                     SseEmitter emitter, AtomicBoolean cancelled) {
        StreamResult result = new StreamResult();
        ScheduledFuture<?> pinger = heartbeat.scheduleAtFixedRate(
                () -> ping(emitter, cancelled), 15, 15, TimeUnit.SECONDS);
        try {
            send(emitter, cancelled, "meta", new MetaEvent(requestId, conversationId, assistantId,
                    modeNames(plan), plan.model(), plan.thinking(),
                    plan.searchFallback() ? "baidu" : properties.getSearch().getProvider(),
                    plan.searchFallback(), plan.travelKitAvailable(), plan.knowledgeAvailable()));

            SseSink sink = new SseSink(emitter, cancelled, result);
            if (plan.modes().contains(ChatMode.EXPERT_TEAM)) {
                ExpertTeamPort.ExpertTeamCommand command = new ExpertTeamPort.ExpertTeamCommand(
                        requestId, traceId, userId, plan.model(), plan.thinking(),
                        plan.modes().contains(ChatMode.SMART_SEARCH), plan.systemPrompt(),
                        modelMessage, request.plan(), history,
                        properties.getExpertTeam().getDeadlineSeconds());
                try {
                    expertTeamPort.stream(command, sink);
                } catch (ExpertTeamPort.ExpertTeamUnavailableException ex) {
                    result.failure = new ChatEvent.Failed(
                            ErrorCode.EXPERT_TEAM_UNAVAILABLE.name(), ex.getMessage());
                }
            } else {
                ToolRuntime runtime = new ToolRuntime(requestId, userId, sink,
                        new ToolBudget(properties.getAgent().getMaxToolCalls()),
                        new ToolBudget(properties.getSearch().getMaxSearchCalls()),
                        new ToolBudget(properties.getSearch().getMaxFetchCalls()),
                        properties.getAgent().getToolResultMaxChars());
                List<AgentTool> tools = toolCatalog.bind(plan.toolNames(), runtime);

                ChatModelPort.ChatCommand command = new ChatModelPort.ChatCommand(
                        plan.model(), properties.getAgent().getTemperature(),
                        properties.getAgent().getMaxOutputTokens(), plan.thinking(),
                        plan.systemPrompt(), history, modelMessage, tools);
                chatModel.stream(command, sink).block();
            }
        } catch (Throwable error) {
            if (isCancelled(error)) {
                result.cancelled = true;
            } else {
                result.error = error;
                log.warn("Chat stream failed for request {}", requestId, error);
            }
        } finally {
            pinger.cancel(false);
            finish(userId, requestId, traceId, conversationId, assistantId, plan, modelMessage,
                    history, result, emitter, cancelled);
        }
    }

    private void finish(String userId, String requestId, String traceId, Long conversationId,
                        Long assistantId, ModePlan plan, String modelMessage,
                        List<ChatMessageView> history, StreamResult result,
                        SseEmitter emitter, AtomicBoolean cancelled) {
        TokenUsage usage = resolveUsage(result, plan, history, modelMessage);
        QuotaSnapshot quota = settleQuietly(userId, requestId, usage.total);
        if (usage.total > 0) {
            try {
                conversationService.recordUsage(requestId, userId, conversationId, plan.model(),
                        usage.prompt, usage.completion, usage.reasoning, usage.total, usage.source);
            } catch (Exception ex) {
                log.warn("Unable to persist token usage for {}", requestId, ex);
            }
        }

        String status = result.cancelled ? "PARTIAL"
                : result.error != null || result.failure != null ? "ERROR" : "OK";
        try {
            conversationService.finishAssistant(userId, assistantId, result.answer.toString(),
                    result.thinking.isEmpty() ? null : result.thinking.toString(),
                    toolCallsJson(result.toolTraces), citationsJson(result), usage.total, status);
        } catch (Exception ex) {
            log.warn("Unable to persist assistant message {}", assistantId, ex);
        }

        if (result.cancelled) {
            completeQuietly(emitter);
            return;
        }

        try {
            if (usage.total > 0) {
                send(emitter, cancelled, "usage", new UsageEvent(usage.prompt, usage.completion,
                        usage.reasoning, usage.total, usage.source, quotaView(quota)));
            }
            if (quota != null && !quota.unlimited() && quota.used() >= quota.limit()) {
                send(emitter, cancelled, "quota_exceeded",
                        new QuotaExceededEvent(quota.used(), quota.limit(), "体验额度已超过限制"));
            }
            if (result.failure != null && result.error == null) {
                send(emitter, cancelled, "error", new ErrorEvent(result.failure.code(),
                        result.failure.message(), traceId));
            } else if (result.error != null) {
                send(emitter, cancelled, "error", new ErrorEvent("MODEL_ERROR",
                        "模型服务暂时不可用，请稍后重试", traceId));
            } else {
                send(emitter, cancelled, "done", new DoneEvent(result.finishReason.get(), assistantId));
            }
        } catch (CancelledStreamException ex) {
            log.debug("SSE client disconnected before final events for {}", requestId);
        } finally {
            completeQuietly(emitter);
        }
    }

    private TokenUsage resolveUsage(StreamResult result, ModePlan plan,
                                    List<ChatMessageView> history, String modelMessage) {
        ChatEvent.Usage apiUsage = result.usage;
        if (apiUsage != null && apiUsage.totalTokens() > 0) {
            return new TokenUsage(apiUsage.promptTokens(), apiUsage.completionTokens(),
                    apiUsage.reasoningTokens(), apiUsage.totalTokens(), apiUsage.source());
        }
        int prompt = estimate(plan.systemPrompt()) + estimate(modelMessage);
        for (ChatMessageView message : history) {
            prompt += estimate(message.content());
        }
        int completion = estimate(result.answer.toString()) + estimate(result.thinking.toString());
        return new TokenUsage(prompt, completion, 0, prompt + completion, "ESTIMATE");
    }

    private QuotaSnapshot settleQuietly(String userId, String requestId, int totalTokens) {
        try {
            return quotaService.settle(userId, requestId, totalTokens);
        } catch (Exception ex) {
            log.error("Unable to settle quota for request {}", requestId, ex);
            try {
                return quotaService.snapshot(userId);
            } catch (Exception ignored) {
                return null;
            }
        }
    }

    private String citationsJson(StreamResult result) {
        List<CitationRef> citations = resolveCitations(result);
        if (citations.isEmpty()) {
            return null;
        }
        try {
            return objectMapper.writeValueAsString(citations);
        } catch (Exception ex) {
            return null;
        }
    }

    private List<CitationRef> resolveCitations(StreamResult result) {
        if (result.citations.isEmpty()) {
            return List.of();
        }
        java.util.Set<String> cited = new java.util.LinkedHashSet<>();
        java.util.regex.Matcher matcher = java.util.regex.Pattern.compile("\\[K(\\d+)]")
                .matcher(result.answer.toString());
        while (matcher.find()) {
            cited.add("K" + matcher.group(1));
        }
        if (cited.isEmpty()) {
            return result.citations.stream()
                    .map(citation -> new CitationRef(citation.ref(), citation.documentId(),
                            citation.fileName(), citation.pageNo(), citation.titlePath(),
                            citation.snippet(), List.of(), citation.rerankScore()))
                    .toList();
        }
        return result.citations.stream().filter(citation -> cited.contains(citation.ref())).toList();
    }

    private String toolCallsJson(List<Map<String, Object>> traces) {
        if (traces.isEmpty()) {
            return null;
        }
        try {
            return objectMapper.writeValueAsString(traces);
        } catch (Exception ex) {
            return null;
        }
    }

    private static QuotaView quotaView(QuotaSnapshot snapshot) {
        if (snapshot == null) {
            return null;
        }
        return new QuotaView(snapshot.used(), snapshot.limit(), snapshot.remaining(),
                snapshot.unlimited());
    }

    private List<ChatMessageView> historyViews(List<MessageRecord> messages) {
        List<ChatMessageView> selected = new ArrayList<>();
        int used = 0;
        for (int i = messages.size() - 1; i >= 0; i--) {
            MessageRecord message = messages.get(i);
            if (message.content() == null || message.content().isBlank()) {
                continue;
            }
            int tokens = estimate(message.content());
            if (!selected.isEmpty() && used + tokens > HISTORY_TOKEN_BUDGET) {
                break;
            }
            selected.add(new ChatMessageView(message.role(), message.content()));
            used += tokens;
        }
        Collections.reverse(selected);
        return selected;
    }

    private static String modelMessage(ModePlan plan, ChatRequest request) {
        String message = request.message();
        if (!isTravelMode(plan) || request.plan() == null) {
            return message;
        }
        TripPlan trip = request.plan();
        StringBuilder context = new StringBuilder("\n\n[出行条件]");
        append(context, "出发城市", trip.departureCity());
        append(context, "城市", trip.city());
        append(context, "开始日期", trip.startDate());
        append(context, "结束日期", trip.endDate());
        append(context, "人数", trip.travelers());
        append(context, "预算", trip.budget());
        append(context, "节奏", trip.pace());
        if (trip.interests() != null && !trip.interests().isEmpty()) {
            append(context, "兴趣", String.join("、", trip.interests()));
        }
        return message + context;
    }

    private static String buildTitle(ModePlan plan, ChatRequest request) {
        TripPlan trip = request.plan();
        if (isTravelMode(plan) && trip != null
                && trip.city() != null && !trip.city().isBlank()) {
            StringBuilder title = new StringBuilder(trip.city().trim());
            if (trip.startDate() != null && trip.endDate() != null) {
                title.append(' ').append(trip.startDate()).append('~').append(trip.endDate());
            } else if (trip.startDate() != null) {
                title.append(' ').append(trip.startDate());
            }
            return title.toString();
        }
        String normalized = request.message().replaceAll("\\s+", " ").trim();
        return normalized.length() <= 30 ? normalized : normalized.substring(0, 30);
    }

    private static boolean isTravelMode(ModePlan plan) {
        return plan.modes().contains(ChatMode.SMART_TRAVEL)
                || plan.modes().contains(ChatMode.EXPERT_TEAM);
    }

    private static List<String> modeNames(ModePlan plan) {
        return plan.modes().stream().map(Enum::name).toList();
    }

    private static void append(StringBuilder builder, String label, Object value) {
        if (value == null || value instanceof String text && text.isBlank()) {
            return;
        }
        if (value instanceof LocalDate date) {
            builder.append("\n").append(label).append("：").append(date);
        } else {
            builder.append("\n").append(label).append("：").append(value);
        }
    }

    private static int estimate(String text) {
        if (text == null || text.isEmpty()) {
            return 0;
        }
        return TOKEN_ENCODING.countTokens(text);
    }

    private void ping(SseEmitter emitter, AtomicBoolean cancelled) {
        if (cancelled.get()) {
            return;
        }
        try {
            synchronized (emitter) {
                emitter.send(SseEmitter.event().comment("ping"));
            }
        } catch (IOException | IllegalStateException ex) {
            cancelled.set(true);
        }
    }

    private static void send(SseEmitter emitter, AtomicBoolean cancelled, String event, Object data) {
        if (cancelled.get()) {
            throw new CancelledStreamException();
        }
        try {
            synchronized (emitter) {
                emitter.send(SseEmitter.event().name(event).data(data, MediaType.APPLICATION_JSON));
            }
        } catch (IOException | IllegalStateException ex) {
            cancelled.set(true);
            throw new CancelledStreamException();
        }
    }

    private static void completeQuietly(SseEmitter emitter) {
        try {
            emitter.complete();
        } catch (Exception ignored) {
            // client already gone
        }
    }

    private static boolean isCancelled(Throwable error) {
        Throwable current = error;
        while (current != null) {
            if (current instanceof CancelledStreamException) {
                return true;
            }
            current = current.getCause();
        }
        return false;
    }

    private static final class CancelledStreamException extends RuntimeException {
    }

    private static final class StreamResult {
        private final StringBuilder thinking = new StringBuilder();
        private final StringBuilder answer = new StringBuilder();
        private final List<Map<String, Object>> toolTraces = new ArrayList<>();
        private final List<CitationRef> citations = new ArrayList<>();
        private final AtomicReference<String> finishReason = new AtomicReference<>("stop");
        private volatile ChatEvent.Usage usage;
        private volatile ChatEvent.Failed failure;
        private volatile Throwable error;
        private volatile boolean cancelled;
    }

    private static final class SseSink implements ChatEventSink {

        private final SseEmitter emitter;
        private final AtomicBoolean cancelled;
        private final StreamResult result;

        private SseSink(SseEmitter emitter, AtomicBoolean cancelled, StreamResult result) {
            this.emitter = emitter;
            this.cancelled = cancelled;
            this.result = result;
        }

        @Override
        public boolean cancelled() {
            return cancelled.get();
        }

        @Override
        public void emit(ChatEvent event) {
            switch (event) {
                case ChatEvent.Thinking thinking -> {
                    result.thinking.append(thinking.text());
                    send(emitter, cancelled, "delta", new DeltaEvent("thinking", thinking.text()));
                }
                case ChatEvent.Answer answer -> {
                    result.answer.append(answer.text());
                    send(emitter, cancelled, "delta", new DeltaEvent("answer", answer.text()));
                }
                case ChatEvent.AgentStarted started -> {
                    Map<String, Object> trace = new LinkedHashMap<>();
                    trace.put("kind", "agent");
                    trace.put("agent", started.agent());
                    trace.put("label", started.label());
                    trace.put("tool", started.tool());
                    trace.put("task", started.task());
                    trace.put("index", started.index());
                    trace.put("total", started.total());
                    trace.put("status", "running");
                    trace.put("output", "");
                    trace.put("thinking", "");
                    result.toolTraces.add(trace);
                    send(emitter, cancelled, "agent_start", new AgentStartEvent(
                            started.agent(), started.label(), started.tool(), started.task(),
                            started.index(), started.total()));
                }
                case ChatEvent.AgentDelta delta -> {
                    String channel = "thinking".equals(delta.channel()) ? "thinking" : "answer";
                    Map<String, Object> trace = findAgentTrace(result, delta.agent());
                    if (trace != null) {
                        Object existing = trace.get(channel);
                        StringBuilder builder = new StringBuilder(existing == null ? "" : existing.toString());
                        appendCapped(builder, delta.text(), MAX_AGENT_TEXT_CHARS);
                        trace.put(channel, builder.toString());
                    }
                    send(emitter, cancelled, "agent_delta",
                            new AgentDeltaEvent(delta.agent(), channel, delta.text()));
                }
                case ChatEvent.AgentFinished finished -> {
                    String output = capText(finished.output(), MAX_AGENT_TEXT_CHARS);
                    Map<String, Object> trace = findAgentTrace(result, finished.agent());
                    if (trace != null) {
                        trace.put("ok", finished.ok());
                        trace.put("status", finished.status());
                        trace.put("ms", finished.ms());
                        if (!output.isEmpty()) {
                            trace.put("output", output);
                        }
                    }
                    send(emitter, cancelled, "agent_end", new AgentEndEvent(
                            finished.agent(), finished.label(), finished.tool(), finished.ok(),
                            finished.status(), finished.ms(), output));
                }
                case ChatEvent.ButlerStatus status -> send(emitter, cancelled, "butler_status",
                        new ButlerStatusEvent(status.phase(), status.text()));
                case ChatEvent.ToolStarted started -> {
                    Map<String, Object> trace = new LinkedHashMap<>();
                    trace.put("tool", started.tool());
                    trace.put("args", started.argsSummary());
                    if (started.agent() != null) {
                        trace.put("kind", "tool");
                        trace.put("agent", started.agent());
                    }
                    result.toolTraces.add(trace);
                    send(emitter, cancelled, "tool_start",
                            new ToolStartEvent(started.tool(), started.argsSummary(), started.agent()));
                }
                case ChatEvent.ToolFinished finished -> {
                    for (int i = result.toolTraces.size() - 1; i >= 0; i--) {
                        Map<String, Object> trace = result.toolTraces.get(i);
                        if (!finished.tool().equals(trace.get("tool"))
                                || trace.containsKey("ok")
                                || "agent".equals(trace.get("kind"))) {
                            continue;
                        }
                        Object traceAgent = trace.get("agent");
                        if (finished.agent() != null) {
                            if (!finished.agent().equals(traceAgent)) {
                                continue;
                            }
                        } else if (traceAgent != null) {
                            continue;
                        }
                        trace.put("ok", finished.ok());
                        trace.put("ms", finished.ms());
                        break;
                    }
                    send(emitter, cancelled, "tool_end",
                            new ToolEndEvent(finished.tool(), finished.ok(), finished.ms(), finished.agent()));
                }
                case ChatEvent.Citations citations -> {
                    if (!citations.citations().isEmpty()) {
                        result.citations.clear();
                        result.citations.addAll(citations.citations());
                        send(emitter, cancelled, "citations", citations.citations());
                    }
                }
                case ChatEvent.Usage usage -> result.usage = usage;
                case ChatEvent.Finished finished -> result.finishReason.set(finished.finishReason());
                case ChatEvent.Failed failed -> result.failure = failed;
            }
        }
    }

    private static Map<String, Object> findAgentTrace(StreamResult result, String agent) {
        for (int i = result.toolTraces.size() - 1; i >= 0; i--) {
            Map<String, Object> trace = result.toolTraces.get(i);
            if ("agent".equals(trace.get("kind")) && agent != null && agent.equals(trace.get("agent"))) {
                return trace;
            }
        }
        return null;
    }

    private static void appendCapped(StringBuilder builder, String text, int maxChars) {
        if (text == null || text.isEmpty() || builder.length() >= maxChars) {
            return;
        }
        int room = maxChars - builder.length();
        builder.append(text.length() <= room ? text : text.substring(0, room));
    }

    private static String capText(String text, int maxChars) {
        if (text == null || text.length() <= maxChars) {
            return text == null ? "" : text;
        }
        return text.substring(0, maxChars);
    }

    private record TokenUsage(int prompt, int completion, int reasoning, int total, String source) {
    }

    private record MetaEvent(String requestId, Long conversationId, Long messageId,
                             List<String> modes, String model, boolean thinking,
                             String searchProvider, boolean searchFallback,
                             boolean travelKitAvailable, boolean knowledgeAvailable) {
    }

    private record ToolStartEvent(String tool, String argsSummary, String agent) {
    }

    private record ToolEndEvent(String tool, boolean ok, long ms, String agent) {
    }

    private record AgentStartEvent(String agent, String label, String tool, String task,
                                   int index, int total) {
    }

    private record AgentDeltaEvent(String agent, String channel, String text) {
    }

    private record AgentEndEvent(String agent, String label, String tool, boolean ok,
                                 String status, long ms, String output) {
    }

    private record ButlerStatusEvent(String phase, String text) {
    }

    private record DeltaEvent(String channel, String text) {
    }

    private record UsageEvent(int prompt, int completion, int reasoning, int total, String source,
                              QuotaView quota) {
    }

    private record QuotaView(long used, long limit, long remaining, boolean unlimited) {
    }

    private record DoneEvent(String finishReason, Long messageId) {
    }

    private record ErrorEvent(String code, String message, String traceId) {
    }

    private record QuotaExceededEvent(long used, long limit, String message) {
    }
}
