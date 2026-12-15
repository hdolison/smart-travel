package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.smarttravel.chat.api.TripPlan;
import com.smarttravel.chat.domain.ChatEvent;
import com.smarttravel.chat.domain.ChatEventSink;
import com.smarttravel.chat.domain.ChatMessageView;
import com.smarttravel.chat.domain.port.ExpertTeamPort;
import com.smarttravel.config.AppProperties;
import jakarta.annotation.PreDestroy;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.ScheduledFuture;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

@Component
public class PythonExpertTeamAdapter implements ExpertTeamPort {

    private static final Logger log = LoggerFactory.getLogger(PythonExpertTeamAdapter.class);
    private static final Duration HEALTH_TIMEOUT = Duration.ofSeconds(3);

    private final AppProperties.ExpertTeam config;
    private final String internalToken;
    private final ObjectMapper objectMapper;
    private final HttpClient httpClient;
    private final ScheduledExecutorService watchdog = Executors.newSingleThreadScheduledExecutor(runnable -> {
        Thread thread = new Thread(runnable, "expert-team-watchdog");
        thread.setDaemon(true);
        return thread;
    });
    private volatile boolean cachedAvailable = false;
    private volatile long nextHealthCheckNanos = 0L;

    public PythonExpertTeamAdapter(AppProperties properties, ObjectMapper objectMapper) {
        this.config = properties.getExpertTeam();
        this.internalToken = config.getInternalToken();
        this.objectMapper = objectMapper;
        this.httpClient = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(config.getConnectTimeout())
                .build();
    }

    @Override
    public boolean available() {
        if (!config.isEnabled()) {
            return false;
        }
        long now = System.nanoTime();
        if (now < nextHealthCheckNanos) {
            return cachedAvailable;
        }
        synchronized (this) {
            now = System.nanoTime();
            if (now < nextHealthCheckNanos) {
                return cachedAvailable;
            }
            boolean ok = probeHealth();
            cachedAvailable = ok;
            nextHealthCheckNanos = now + Math.max(0, config.getHealthCacheSeconds()) * 1_000_000_000L;
            return ok;
        }
    }

    private boolean probeHealth() {
        try {
            HttpRequest request = HttpRequest.newBuilder(endpoint("/health"))
                    .timeout(HEALTH_TIMEOUT)
                    .GET()
                    .build();
            HttpResponse<Void> response = httpClient.send(request, HttpResponse.BodyHandlers.discarding());
            return response.statusCode() == 200;
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            return false;
        } catch (Exception ex) {
            log.debug("expert-team health probe failed: {}", ex.getClass().getSimpleName());
            return false;
        }
    }

    @Override
    public void stream(ExpertTeamCommand command, ChatEventSink sink) {
        if (!config.isEnabled()) {
            throw new ExpertTeamUnavailableException();
        }
        HttpRequest request;
        try {
            byte[] body = objectMapper.writeValueAsBytes(toRequest(command));
            request = HttpRequest.newBuilder(endpoint("/internal/expert/stream"))
                    .timeout(config.getStreamTimeout())
                    .header("Content-Type", "application/json")
                    .header("Accept", "text/event-stream")
                    .header("X-Internal-Token", internalToken == null ? "" : internalToken)
                    .POST(HttpRequest.BodyPublishers.ofByteArray(body))
                    .build();
        } catch (Exception ex) {
            log.warn("expert-team request build failed: {}", ex.getClass().getSimpleName());
            throw new ExpertTeamUnavailableException("多助手协作请求构造失败", ex);
        }
        HttpResponse<InputStream> response;
        try {
            response = httpClient.send(request, HttpResponse.BodyHandlers.ofInputStream());
        } catch (InterruptedException ex) {
            Thread.currentThread().interrupt();
            throw new ExpertTeamUnavailableException("多助手协作请求被中断");
        } catch (Exception ex) {
            log.warn("expert-team stream request failed: {}", ex.getClass().getSimpleName());
            throw new ExpertTeamUnavailableException("多助手协作暂时不可用", ex);
        }
        if (response.statusCode() != 200) {
            closeQuietly(response.body());
            log.warn("expert-team stream returned HTTP {}", response.statusCode());
            throw new ExpertTeamUnavailableException();
        }
        readEvents(response.body(), sink);
    }

    private void readEvents(InputStream body, ChatEventSink sink) {
        AtomicBoolean closedByWatchdog = new AtomicBoolean(false);
        ScheduledFuture<?> future = watchdog.scheduleAtFixedRate(() -> {
            if (sink.cancelled()) {
                closedByWatchdog.set(true);
                closeQuietly(body);
            }
        }, 1, 1, TimeUnit.SECONDS);
        String currentEvent = null;
        StringBuilder currentData = null;
        boolean terminal = false;
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(body, StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                if (line.isEmpty()) {
                    if (currentEvent != null && currentData != null) {
                        terminal = dispatch(currentEvent, currentData.toString(), sink) || terminal;
                    }
                    currentEvent = null;
                    currentData = null;
                    continue;
                }
                if (line.startsWith(":")) {
                    continue;
                }
                if (line.startsWith("event:")) {
                    currentEvent = line.substring("event:".length()).trim();
                } else if (line.startsWith("data:")) {
                    String chunk = line.substring("data:".length());
                    if (chunk.startsWith(" ")) {
                        chunk = chunk.substring(1);
                    }
                    if (currentData == null) {
                        currentData = new StringBuilder();
                    } else {
                        currentData.append('\n');
                    }
                    currentData.append(chunk);
                }
            }
            if (currentEvent != null && currentData != null) {
                terminal = dispatch(currentEvent, currentData.toString(), sink) || terminal;
            }
        } catch (IOException ex) {
            if (sink.cancelled() || closedByWatchdog.get()) {
                return;
            }
            log.warn("expert-team stream read failed: {}", ex.getClass().getSimpleName());
            throw new ExpertTeamUnavailableException("多助手协作连接中断");
        } finally {
            future.cancel(false);
            closeQuietly(body);
        }
        if (sink.cancelled()) {
            return;
        }
        if (!terminal) {
            throw new ExpertTeamUnavailableException("多助手协作响应不完整");
        }
    }

    private boolean dispatch(String event, String data, ChatEventSink sink) {
        JsonNode node;
        try {
            node = objectMapper.readTree(data);
        } catch (Exception ex) {
            log.debug("expert-team malformed event ignored: {}", event);
            return false;
        }
        return switch (event) {
            case "butler_status" -> {
                sink.emit(new ChatEvent.ButlerStatus(
                        node.path("phase").asText(""),
                        node.path("text").asText("")));
                yield false;
            }
            case "agent_start" -> {
                sink.emit(new ChatEvent.AgentStarted(
                        node.path("agent").asText(""),
                        node.path("label").asText(""),
                        node.path("tool").asText(""),
                        node.path("task").asText(""),
                        node.path("index").asInt(0),
                        node.path("total").asInt(0)));
                yield false;
            }
            case "agent_delta" -> {
                String text = node.path("text").asText("");
                if (!text.isEmpty()) {
                    String channel = node.path("channel").asText("answer");
                    sink.emit(new ChatEvent.AgentDelta(
                            node.path("agent").asText(""),
                            "thinking".equals(channel) ? "thinking" : "answer",
                            text));
                }
                yield false;
            }
            case "agent_end" -> {
                boolean ok = node.path("ok").asBoolean(false);
                sink.emit(new ChatEvent.AgentFinished(
                        node.path("agent").asText(""),
                        node.path("label").asText(""),
                        node.path("tool").asText(""),
                        ok,
                        node.path("status").asText(ok ? "ok" : "error"),
                        node.path("ms").asLong(0),
                        node.path("output").asText("")));
                yield false;
            }
            case "tool_start" -> {
                sink.emit(new ChatEvent.ToolStarted(
                        node.path("tool").asText(""),
                        node.path("argsSummary").asText(""),
                        optionalText(node, "agent")));
                yield false;
            }
            case "tool_end" -> {
                sink.emit(new ChatEvent.ToolFinished(
                        node.path("tool").asText(""),
                        node.path("ok").asBoolean(true),
                        node.path("ms").asLong(0),
                        optionalText(node, "agent")));
                yield false;
            }
            case "delta" -> {
                String text = node.path("text").asText("");
                String channel = node.path("channel").asText("answer");
                if (!text.isEmpty()) {
                    if ("thinking".equals(channel)) {
                        sink.emit(new ChatEvent.Thinking(text));
                    } else {
                        sink.emit(new ChatEvent.Answer(text));
                    }
                }
                yield false;
            }
            case "usage" -> {
                String source = node.path("source").asText("API");
                sink.emit(new ChatEvent.Usage(
                        node.path("prompt").asInt(0),
                        node.path("completion").asInt(0),
                        node.path("reasoning").asInt(0),
                        node.path("total").asInt(0),
                        source == null || source.isBlank() ? "API" : source));
                yield false;
            }
            case "error" -> {
                String code = node.path("code").asText("EXPERT_ERROR");
                String message = node.path("message").asText("多助手协作暂时不可用");
                sink.emit(new ChatEvent.Failed(code, message));
                yield true;
            }
            case "done" -> {
                sink.emit(new ChatEvent.Finished(node.path("finishReason").asText("stop")));
                yield true;
            }
            default -> false;
        };
    }

    private static String optionalText(JsonNode node, String field) {
        JsonNode value = node.get(field);
        if (value == null || value.isNull()) {
            return null;
        }
        String text = value.asText("");
        return text.isBlank() ? null : text;
    }

    private InternalRequest toRequest(ExpertTeamCommand command) {
        List<HistoryMessage> history = command.history() == null ? List.of()
                : command.history().stream()
                .map(message -> new HistoryMessage(message.role(), message.content()))
                .toList();
        return new InternalRequest(command.requestId(), command.traceId(), command.userId(),
                command.model(), command.thinking(), command.searchEnabled(),
                command.systemPrompt(), command.userMessage(), command.trip(), history,
                command.deadlineSeconds());
    }

    private URI endpoint(String path) {
        String base = config.getBaseUrl() == null ? "" : config.getBaseUrl().trim();
        while (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        return URI.create(base + path);
    }

    private static void closeQuietly(InputStream input) {
        if (input == null) {
            return;
        }
        try {
            input.close();
        } catch (IOException ignored) {
            // already closed
        }
    }

    @PreDestroy
    public void shutdown() {
        watchdog.shutdownNow();
    }

    private record InternalRequest(String requestId, String traceId, String userId, String model,
                                   boolean thinking, boolean searchEnabled, String systemPrompt,
                                   String userMessage, TripPlan trip, List<HistoryMessage> history,
                                   int deadlineSeconds) {
    }

    private record HistoryMessage(String role, String content) {
    }
}
