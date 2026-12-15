package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.smarttravel.chat.api.TripPlan;
import com.smarttravel.chat.domain.ChatEvent;
import com.smarttravel.chat.domain.ChatEventSink;
import com.smarttravel.chat.domain.ChatMessageView;
import com.smarttravel.chat.domain.port.ExpertTeamPort;
import com.smarttravel.config.AppProperties;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class PythonExpertTeamAdapterTest {

    private final ObjectMapper objectMapper = new ObjectMapper()
            .registerModule(new JavaTimeModule())
            .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS);
    private HttpServer server;
    private PythonExpertTeamAdapter adapter;

    @AfterEach
    void tearDown() {
        if (adapter != null) {
            adapter.shutdown();
        }
        if (server != null) {
            server.stop(0);
        }
    }

    @Test
    void streamMapsSseEventsAndSendsTokenAndPayload() throws Exception {
        AtomicReference<String> tokenHeader = new AtomicReference<>();
        AtomicReference<String> contentType = new AtomicReference<>();
        AtomicReference<String> method = new AtomicReference<>();
        AtomicReference<String> path = new AtomicReference<>();
        AtomicReference<String> capturedBody = new AtomicReference<>();
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/internal/expert/stream", exchange -> {
            method.set(exchange.getRequestMethod());
            path.set(exchange.getRequestURI().getPath());
            tokenHeader.set(exchange.getRequestHeaders().getFirst("X-Internal-Token"));
            contentType.set(exchange.getRequestHeaders().getFirst("Content-Type"));
            capturedBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            String sse = """
                    : ping

                    event: tool_start
                    data: {"tool":"expert_itinerary","argsSummary":"plan"}

                    event: unknown_event
                    data: {"ignored":true}

                    event: delta
                    data: {"channel":"thinking","text":"先想"}

                    event: delta
                    data: {"channel":"answer","text":"答案"}

                    event: tool_end
                    data: {"tool":"expert_itinerary","ok":false,"ms":12}

                    event: usage
                    data: {"prompt":1,"completion":2,"reasoning":3,"total":6,"source":"API"}

                    event: done
                    data: {"finishReason":"stop"}

                    """;
            byte[] bytes = sse.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "text/event-stream");
            exchange.sendResponseHeaders(200, bytes.length);
            try (OutputStream out = exchange.getResponseBody()) {
                out.write(bytes);
            }
        });
        server.start();
        adapter = adapter(server, true, "");

        RecordingSink sink = new RecordingSink();
        adapter.stream(command(), sink);

        assertThat(method.get()).isEqualTo("POST");
        assertThat(path.get()).isEqualTo("/internal/expert/stream");
        assertThat(tokenHeader.get()).isEqualTo("secret-token");
        assertThat(contentType.get()).contains("application/json");

        JsonNode payload = objectMapper.readTree(capturedBody.get());
        assertThat(payload.path("requestId").asText()).isEqualTo("req-1");
        assertThat(payload.path("traceId").asText()).isEqualTo("trace-1");
        assertThat(payload.path("userId").asText()).isEqualTo("u-1");
        assertThat(payload.path("model").asText()).isEqualTo("test-model");
        assertThat(payload.path("thinking").asBoolean()).isTrue();
        assertThat(payload.path("searchEnabled").asBoolean()).isTrue();
        assertThat(payload.path("systemPrompt").asText()).isEqualTo("system");
        assertThat(payload.path("userMessage").asText()).isEqualTo("message\n[出行条件]");
        assertThat(payload.path("deadlineSeconds").asInt()).isEqualTo(170);
        assertThat(payload.path("trip").path("departureCity").asText()).isEqualTo("广州");
        assertThat(payload.path("trip").path("city").asText()).isEqualTo("长沙");
        assertThat(payload.path("trip").path("startDate").asText()).isEqualTo("2026-12-20");
        assertThat(payload.path("trip").path("endDate").asText()).isEqualTo("2026-12-22");
        assertThat(payload.path("history").size()).isEqualTo(2);
        assertThat(payload.path("history").get(0).path("role").asText()).isEqualTo("user");
        assertThat(payload.path("history").get(1).path("content").asText()).isEqualTo("您好");

        assertThat(sink.events).containsExactly(
                new ChatEvent.ToolStarted("expert_itinerary", "plan"),
                new ChatEvent.Thinking("先想"),
                new ChatEvent.Answer("答案"),
                new ChatEvent.ToolFinished("expert_itinerary", false, 12),
                new ChatEvent.Usage(1, 2, 3, 6, "API"),
                new ChatEvent.Finished("stop"));
    }

    @Test
    void streamMapsAgentDispatchAndNestedToolEvents() throws Exception {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/internal/expert/stream", exchange -> {
            String sse = """
                    event: butler_status
                    data: {"phase":"planning","text":"管家正在分析需求"}

                    event: agent_start
                    data: {"agent":"itinerary","label":"行程助手","tool":"expert_itinerary","task":"规划长沙3日行程","index":1,"total":2}

                    event: tool_start
                    data: {"tool":"plan_itinerary","argsSummary":"{\\"city\\":\\"长沙\\"}","agent":"itinerary"}

                    event: agent_delta
                    data: {"agent":"itinerary","channel":"thinking","text":"先查景点"}

                    event: agent_delta
                    data: {"agent":"itinerary","channel":"answer","text":"D1 岳麓山"}

                    event: tool_end
                    data: {"tool":"plan_itinerary","ok":true,"ms":88,"agent":"itinerary"}

                    event: agent_end
                    data: {"agent":"itinerary","label":"行程助手","tool":"expert_itinerary","ok":true,"status":"ok","ms":120,"output":"D1 岳麓山"}

                    event: butler_status
                    data: {"phase":"synthesizing","text":"管家正在汇总"}

                    event: done
                    data: {"finishReason":"stop"}

                    """;
            byte[] bytes = sse.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "text/event-stream");
            exchange.sendResponseHeaders(200, bytes.length);
            try (OutputStream out = exchange.getResponseBody()) {
                out.write(bytes);
            }
        });
        server.start();
        adapter = adapter(server, true, "");

        RecordingSink sink = new RecordingSink();
        adapter.stream(command(), sink);

        assertThat(sink.events).containsExactly(
                new ChatEvent.ButlerStatus("planning", "管家正在分析需求"),
                new ChatEvent.AgentStarted("itinerary", "行程助手", "expert_itinerary",
                        "规划长沙3日行程", 1, 2),
                new ChatEvent.ToolStarted("plan_itinerary", "{\"city\":\"长沙\"}", "itinerary"),
                new ChatEvent.AgentDelta("itinerary", "thinking", "先查景点"),
                new ChatEvent.AgentDelta("itinerary", "answer", "D1 岳麓山"),
                new ChatEvent.ToolFinished("plan_itinerary", true, 88, "itinerary"),
                new ChatEvent.AgentFinished("itinerary", "行程助手", "expert_itinerary",
                        true, "ok", 120, "D1 岳麓山"),
                new ChatEvent.ButlerStatus("synthesizing", "管家正在汇总"),
                new ChatEvent.Finished("stop"));
    }

    @Test
    void nonOkResponseThrowsUnavailableWithNoEvents() throws Exception {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/internal/expert/stream", exchange -> {
            byte[] bytes = "{\"detail\":\"nope\"}".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(503, bytes.length);
            try (OutputStream out = exchange.getResponseBody()) {
                out.write(bytes);
            }
        });
        server.start();
        adapter = adapter(server, true, "");
        RecordingSink sink = new RecordingSink();

        assertThatThrownBy(() -> adapter.stream(command(), sink))
                .isInstanceOf(ExpertTeamPort.ExpertTeamUnavailableException.class);
        assertThat(sink.events).isEmpty();
    }

    @Test
    void availableCachesHealthProbe() throws Exception {
        AtomicInteger healthCalls = new AtomicInteger();
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/health", exchange -> {
            healthCalls.incrementAndGet();
            exchange.sendResponseHeaders(200, -1);
            exchange.close();
        });
        server.start();
        adapter = adapter(server, true, "30");

        assertThat(adapter.available()).isTrue();
        assertThat(adapter.available()).isTrue();
        assertThat(healthCalls.get()).isEqualTo(1);
    }

    @Test
    void disabledAdapterIsUnavailableWithoutHealthCall() throws Exception {
        AtomicInteger healthCalls = new AtomicInteger();
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/health", exchange -> {
            healthCalls.incrementAndGet();
            exchange.sendResponseHeaders(200, -1);
            exchange.close();
        });
        server.start();
        adapter = adapter(server, false, "30");

        assertThat(adapter.available()).isFalse();
        assertThat(healthCalls.get()).isZero();
        assertThatThrownBy(() -> adapter.stream(command(), new RecordingSink()))
                .isInstanceOf(ExpertTeamPort.ExpertTeamUnavailableException.class);
    }

    @Test
    void cancelledSinkClosesBlockedStream() throws Exception {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.setExecutor(Executors.newCachedThreadPool());
        server.createContext("/internal/expert/stream", exchange -> {
            exchange.getResponseHeaders().add("Content-Type", "text/event-stream");
            exchange.sendResponseHeaders(200, 0);
            try (OutputStream out = exchange.getResponseBody()) {
                out.write("event: tool_start\ndata: {\"tool\":\"expert_map\"}\n\n"
                        .getBytes(StandardCharsets.UTF_8));
                out.flush();
                for (int i = 0; i < 50; i++) {
                    Thread.sleep(100);
                    out.write(": ping\n\n".getBytes(StandardCharsets.UTF_8));
                    out.flush();
                }
            } catch (IOException | InterruptedException ignored) {
                // client closed the stream
            } finally {
                exchange.close();
            }
        });
        server.start();
        adapter = adapter(server, true, "30");
        AtomicBoolean cancelled = new AtomicBoolean(false);
        RecordingSink sink = new RecordingSink() {
            @Override
            public void emit(ChatEvent event) {
                super.emit(event);
                cancelled.set(true);
            }

            @Override
            public boolean cancelled() {
                return cancelled.get();
            }
        };

        long started = System.nanoTime();
        adapter.stream(command(), sink);
        long elapsedMs = (System.nanoTime() - started) / 1_000_000L;

        assertThat(sink.events).containsExactly(new ChatEvent.ToolStarted("expert_map", ""));
        assertThat(elapsedMs).isLessThan(3_000L);
    }

    @Test
    void streamWithoutTerminalEventThrowsUnavailable() throws Exception {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/internal/expert/stream", exchange -> {
            byte[] bytes = "event: delta\ndata: {\"channel\":\"answer\",\"text\":\"半截\"}\n\n"
                    .getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(200, bytes.length);
            try (OutputStream out = exchange.getResponseBody()) {
                out.write(bytes);
            }
        });
        server.start();
        adapter = adapter(server, true, "");
        RecordingSink sink = new RecordingSink();

        assertThatThrownBy(() -> adapter.stream(command(), sink))
                .isInstanceOf(ExpertTeamPort.ExpertTeamUnavailableException.class);
        assertThat(sink.events).containsExactly(new ChatEvent.Answer("半截"));
    }

    private PythonExpertTeamAdapter adapter(HttpServer httpServer, boolean enabled, String cacheSeconds) {
        AppProperties properties = new AppProperties();
        AppProperties.ExpertTeam config = properties.getExpertTeam();
        config.setEnabled(enabled);
        config.setBaseUrl("http://127.0.0.1:" + httpServer.getAddress().getPort());
        config.setInternalToken("secret-token");
        config.setHealthCacheSeconds(cacheSeconds.isBlank() ? 0 : Integer.parseInt(cacheSeconds));
        return new PythonExpertTeamAdapter(properties, objectMapper);
    }

    private static ExpertTeamPort.ExpertTeamCommand command() {
        return new ExpertTeamPort.ExpertTeamCommand("req-1", "trace-1", "u-1", "test-model",
                true, true, "system", "message\n[出行条件]", trip(),
                List.of(new ChatMessageView("user", "你好"),
                        new ChatMessageView("assistant", "您好")), 170);
    }

    private static TripPlan trip() {
        return new TripPlan("广州", "长沙", LocalDate.of(2026, 12, 20),
                LocalDate.of(2026, 12, 22), 2, "3000", "适中", List.of("亲子"));
    }

    private static class RecordingSink implements ChatEventSink {
        final List<ChatEvent> events = new ArrayList<>();

        @Override
        public void emit(ChatEvent event) {
            events.add(event);
        }
    }
}
