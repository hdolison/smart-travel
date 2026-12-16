package com.smarttravel.chat.application;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.smarttravel.chat.api.ChatController;
import com.smarttravel.chat.api.ChatRequest;
import com.smarttravel.chat.domain.ChatEvent;
import com.smarttravel.chat.domain.ChatEventSink;
import com.smarttravel.chat.domain.ChatMode;
import com.smarttravel.chat.domain.port.ChatModelPort;
import com.smarttravel.chat.domain.port.ExpertTeamPort;
import com.smarttravel.chat.domain.port.ToolCatalogPort;
import com.smarttravel.config.AppProperties;
import com.smarttravel.conversation.application.ConversationService;
import com.smarttravel.conversation.domain.ConversationRecord;
import com.smarttravel.conversation.domain.MessageRecord;
import com.smarttravel.quota.application.QuotaService;
import com.smarttravel.quota.domain.QuotaSnapshot;
import com.smarttravel.shared.error.DomainException;
import com.smarttravel.shared.error.ErrorCode;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.nio.charset.StandardCharsets;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.asyncDispatch;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.request;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class ChatServiceTest {

    private final ObjectMapper objectMapper = new ObjectMapper().findAndRegisterModules();
    private final AppProperties properties = new AppProperties();
    private ModeRouter modeRouter;
    private ToolCatalogPort toolCatalog;
    private ChatModelPort chatModel;
    private QuotaService quotaService;
    private ConversationService conversationService;
    private FakeExpertTeamPort expertTeamPort;
    private ChatService chatService;
    private MockMvc mockMvc;

    @BeforeEach
    void setUp() {
        modeRouter = mock(ModeRouter.class);
        toolCatalog = mock(ToolCatalogPort.class);
        chatModel = mock(ChatModelPort.class);
        quotaService = mock(QuotaService.class);
        conversationService = mock(ConversationService.class);
        expertTeamPort = new FakeExpertTeamPort();
        chatService = new ChatService(modeRouter, toolCatalog, chatModel, expertTeamPort,
                quotaService, conversationService, properties, objectMapper);
        mockMvc = MockMvcBuilders.standaloneSetup(new ChatController(chatService)).build();

        when(quotaService.acquire(anyString(), anyString()))
                .thenReturn(new QuotaSnapshot("u1", 0, 1000, 1000, false, false));
        when(quotaService.settle(anyString(), anyString(), anyLong()))
                .thenReturn(new QuotaSnapshot("u1", 45, 1000, 955, false, false));
        when(conversationService.create(anyString(), anyString(), anyList(), any(), any(), any()))
                .thenReturn(new ConversationRecord(1L, "u1", "title",
                        List.of("EXPERT_TEAM"), null, null, null, LocalDateTime.now()));
        when(conversationService.startAssistant(anyString(), anyLong(), anyList()))
                .thenReturn(new MessageRecord(2L, 5, "assistant", "", null,
                        List.of("EXPERT_TEAM"), null, null, 0, "STREAMING", LocalDateTime.now()));

        SecurityContextHolder.getContext().setAuthentication(
                new UsernamePasswordAuthenticationToken("u1", null, List.of()));
    }

    @AfterEach
    void tearDown() {
        SecurityContextHolder.clearContext();
    }

    @Test
    void expertTeamIsUnavailableBeforeQuotaOrConversation() {
        ModePlan plan = new ModePlan(List.of(ChatMode.EXPERT_TEAM), Set.of(), false,
                "test-model", "sys prompt", false, true, false);
        when(modeRouter.resolve(anyList())).thenReturn(plan);
        expertTeamPort.available = false;

        ChatRequest request = new ChatRequest(null, List.of("EXPERT_TEAM"), "查长沙酒店");

        assertThatThrownBy(() -> chatService.stream("u1", request))
                .isInstanceOf(DomainException.class)
                .extracting(ex -> ((DomainException) ex).errorCode())
                .isEqualTo(ErrorCode.EXPERT_TEAM_UNAVAILABLE);
        verifyNoInteractions(quotaService, conversationService, chatModel, toolCatalog);
    }

    @Test
    void expertTeamStreamsEventsUsesNaturalLanguageAndSettlesUsageOnce() throws Exception {
        ModePlan plan = new ModePlan(List.of(ChatMode.EXPERT_TEAM, ChatMode.SMART_SEARCH), Set.of(),
                true, "test-model", "sys prompt", false, true, false);
        when(modeRouter.resolve(anyList())).thenReturn(plan);

        String json = """
                {"modes":["EXPERT_TEAM","SMART_SEARCH"],
                 "message":"帮我安排12月20-22日去长沙行程"}
                """;
        MvcResult started = mockMvc.perform(post("/api/v1/chat/stream")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(json))
                .andExpect(request().asyncStarted())
                .andReturn();
        mockMvc.perform(asyncDispatch(started)).andExpect(status().isOk());
        String body = started.getResponse().getContentAsString(StandardCharsets.UTF_8);

        assertThat(body)
                .contains("event:meta")
                .contains("event:tool_start")
                .contains("event:delta")
                .contains("回答")
                .contains("event:usage")
                .contains("event:done")
                .doesNotContain("event:error");

        ExpertTeamPort.ExpertTeamCommand command = expertTeamPort.command.get();
        assertThat(command).isNotNull();
        assertThat(command.thinking()).isTrue();
        assertThat(command.searchEnabled()).isTrue();
        assertThat(command.systemPrompt()).isEqualTo("sys prompt");
        assertThat(command.userMessage())
                .isEqualTo("帮我安排12月20-22日去长沙行程")
                .doesNotContain("[出行条件]");
        assertThat(command.history()).isEmpty();
        assertThat(command.deadlineSeconds()).isEqualTo(170);

        verify(quotaService).acquire(eq("u1"), anyString());
        verify(quotaService, times(1)).settle(eq("u1"), anyString(), eq(45L));
        verify(conversationService).create(eq("u1"),
                eq("帮我安排12月20-22日去长沙行程"),
                eq(List.of("EXPERT_TEAM", "SMART_SEARCH")), isNull(), isNull(), isNull());
        verify(conversationService).finishAssistant(eq("u1"), eq(2L), eq("回答"), isNull(),
                contains("expert_itinerary"), isNull(), eq(45), eq("OK"));
        verify(conversationService).recordUsage(anyString(), eq("u1"), eq(1L), eq("test-model"),
                eq(10), eq(20), eq(5), eq(45), eq("API"));
        verify(chatModel, never()).stream(any(), any());
        verifyNoInteractions(toolCatalog);
    }

    @Test
    void existingConversationLoadsPairedHistoryWithWideCandidateWindow() throws Exception {
        ModePlan plan = new ModePlan(List.of(ChatMode.EXPERT_TEAM), Set.of(), false,
                "test-model", "sys prompt", false, true, false);
        when(modeRouter.resolve(anyList())).thenReturn(plan);
        when(conversationService.recentMessages(9L, "u1", 100)).thenReturn(List.of(
                message(1, "user", "帮我规划长沙三天行程", "OK"),
                message(2, "assistant", "长".repeat(20_000), "OK"),
                message(3, "user", "改成单程，玩 3 天", "OK"),
                message(4, "assistant", "已按单程更新", "OK")));

        String json = """
                {"conversationId":9,"modes":["EXPERT_TEAM"],"message":"预算改成 2000"}
                """;
        MvcResult started = mockMvc.perform(post("/api/v1/chat/stream")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(json))
                .andExpect(request().asyncStarted())
                .andReturn();
        mockMvc.perform(asyncDispatch(started)).andExpect(status().isOk());

        ExpertTeamPort.ExpertTeamCommand command = expertTeamPort.command.get();
        assertThat(command.history()).hasSize(4);
        assertThat(command.history().get(0).content()).isEqualTo("帮我规划长沙三天行程");
        assertThat(command.history().get(1).content()).contains("内容过长，已截断");
        assertThat(command.history().get(2).content()).isEqualTo("改成单程，玩 3 天");
        assertThat(command.history().get(3).content()).isEqualTo("已按单程更新");
        verify(conversationService).recentMessages(9L, "u1", 100);
    }

    private static MessageRecord message(int seq, String role, String content, String status) {
        return new MessageRecord((long) seq, seq, role, content, null, List.of(),
                null, null, 0, status, LocalDateTime.now());
    }

    @Test
    void expertTeamStreamsAgentChannelsAndPersistsGroupedTraces() throws Exception {
        ModePlan plan = new ModePlan(List.of(ChatMode.EXPERT_TEAM), Set.of(), false,
                "test-model", "sys prompt", false, true, false);
        when(modeRouter.resolve(anyList())).thenReturn(plan);
        expertTeamPort.richEvents = true;

        String json = """
                {"modes":["EXPERT_TEAM"],"message":"查长沙天气"}
                """;
        MvcResult started = mockMvc.perform(post("/api/v1/chat/stream")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(json))
                .andExpect(request().asyncStarted())
                .andReturn();
        mockMvc.perform(asyncDispatch(started)).andExpect(status().isOk());
        String body = started.getResponse().getContentAsString(StandardCharsets.UTF_8);

        assertThat(body)
                .contains("event:butler_status")
                .contains("\"phase\":\"planning\"")
                .contains("event:agent_start")
                .contains("\"label\":\"天气助手\"")
                .contains("event:agent_delta")
                .contains("\"channel\":\"thinking\"")
                .contains("event:tool_start")
                .contains("\"agent\":\"map\"")
                .contains("event:tool_end")
                .contains("event:agent_end")
                .contains("\"status\":\"ok\"")
                .contains("event:done");

        verify(conversationService).finishAssistant(eq("u1"), eq(2L), eq("回答"), isNull(),
                argThat(traces -> traces != null
                        && traces.contains("\"kind\":\"agent\"")
                        && traces.contains("\"agent\":\"map\"")
                        && traces.contains("\"label\":\"天气助手\"")
                        && traces.contains("\"output\":\"长沙晴\"")
                        && traces.contains("\"tool\":\"map_geocode\"")),
                isNull(), eq(45), eq("OK"));
    }

    @Test
    void expertTeamUnavailableMidStreamEmitsErrorAndStillSettles() throws Exception {
        ModePlan plan = new ModePlan(List.of(ChatMode.EXPERT_TEAM), Set.of(), false,
                "test-model", "sys prompt", false, true, false);
        when(modeRouter.resolve(anyList())).thenReturn(plan);
        expertTeamPort.failMidStream = true;

        String json = """
                {"modes":["EXPERT_TEAM"],"message":"查天气"}
                """;
        MvcResult started = mockMvc.perform(post("/api/v1/chat/stream")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(json))
                .andExpect(request().asyncStarted())
                .andReturn();
        mockMvc.perform(asyncDispatch(started)).andExpect(status().isOk());
        String body = started.getResponse().getContentAsString(StandardCharsets.UTF_8);

        assertThat(body)
                .contains("event:usage")
                .contains("event:error")
                .contains("EXPERT_TEAM_UNAVAILABLE")
                .doesNotContain("event:done");
        verify(quotaService, times(1)).settle(eq("u1"), anyString(), eq(45L));
        verify(conversationService).finishAssistant(eq("u1"), eq(2L), eq("部分回答"), isNull(),
                anyString(), isNull(), eq(45), eq("ERROR"));
    }

    private static class FakeExpertTeamPort implements ExpertTeamPort {
        volatile boolean available = true;
        volatile boolean failMidStream;
        volatile boolean richEvents;
        final AtomicReference<ExpertTeamCommand> command = new AtomicReference<>();

        @Override
        public void stream(ExpertTeamCommand cmd, ChatEventSink sink) {
            command.set(cmd);
            if (richEvents) {
                sink.emit(new ChatEvent.ButlerStatus("planning", "管家正在分析需求"));
                sink.emit(new ChatEvent.AgentStarted("map", "天气助手", "expert_map",
                        "查询长沙天气", 1, 1));
                sink.emit(new ChatEvent.AgentDelta("map", "thinking", "先地理编码"));
                sink.emit(new ChatEvent.ToolStarted("map_geocode", "{\"address\":\"长沙\"}", "map"));
                sink.emit(new ChatEvent.AgentDelta("map", "answer", "长沙晴"));
                sink.emit(new ChatEvent.ToolFinished("map_geocode", true, 9, "map"));
                sink.emit(new ChatEvent.AgentFinished("map", "天气助手", "expert_map",
                        true, "ok", 20, "长沙晴"));
                sink.emit(new ChatEvent.ButlerStatus("synthesizing", "管家正在汇总"));
                sink.emit(new ChatEvent.Answer("回答"));
                sink.emit(new ChatEvent.Usage(10, 20, 5, 45, "API"));
                sink.emit(new ChatEvent.Finished("stop"));
                return;
            }
            sink.emit(new ChatEvent.ToolStarted("expert_itinerary", "{}"));
            sink.emit(new ChatEvent.ToolFinished("expert_itinerary", true, 5));
            if (failMidStream) {
                sink.emit(new ChatEvent.Answer("部分回答"));
                sink.emit(new ChatEvent.Usage(10, 20, 5, 45, "API"));
                throw new ExpertTeamUnavailableException();
            }
            sink.emit(new ChatEvent.Answer("回答"));
            sink.emit(new ChatEvent.Usage(10, 20, 5, 45, "API"));
            sink.emit(new ChatEvent.Finished("stop"));
        }

        @Override
        public boolean available() {
            return available;
        }
    }
}
