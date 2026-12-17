package com.smarttravel.chat.application;

import com.smarttravel.chat.domain.AgentTool;
import com.smarttravel.chat.domain.ChatMode;
import com.smarttravel.chat.domain.ToolRuntime;
import com.smarttravel.chat.domain.port.ToolCatalogPort;
import com.smarttravel.config.AppProperties;
import com.smarttravel.shared.error.DomainException;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Set;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class ModeRouterTest {

    private static final Set<String> ALL_TOOLS = Set.of(
            "deepseek_web_search", "deepseek_read_url",
            "map_geocode", "weather_forecast", "map_directions",
            "search_spots", "plan_itinerary", "list_covered_cities");

    @Test
    void emptyModesExposeNoToolsAndNoThinking() {
        ModeRouter router = router(ALL_TOOLS);

        ModePlan plan = router.resolve(List.of());

        assertThat(plan.modes()).isEmpty();
        assertThat(plan.toolNames()).isEmpty();
        assertThat(plan.thinking()).isFalse();
        assertThat(plan.systemPrompt()).contains("本轮未开启任何能力");
    }

    @Test
    void deepThinkingEnablesThinkingWithoutTools() {
        ModeRouter router = router(ALL_TOOLS);

        ModePlan plan = router.resolve(List.of("DEEP_THINKING"));

        assertThat(plan.thinking()).isTrue();
        assertThat(plan.toolNames()).isEmpty();
        assertThat(plan.model()).isEqualTo("reasoning-model");
    }

    @Test
    void searchAndTravelTakeUnionOfTools() {
        ModeRouter router = router(ALL_TOOLS);

        ModePlan plan = router.resolve(List.of("SMART_TRAVEL", "SMART_SEARCH"));

        assertThat(plan.toolNames()).containsExactlyInAnyOrder(
                "deepseek_web_search", "deepseek_read_url",
                "map_geocode", "weather_forecast", "map_directions",
                "search_spots", "plan_itinerary", "list_covered_cities");
        assertThat(plan.thinking()).isFalse();
        assertThat(plan.searchFallback()).isFalse();
        assertThat(plan.travelKitAvailable()).isTrue();
        assertThat(plan.modes()).containsExactly(ChatMode.SMART_SEARCH, ChatMode.SMART_TRAVEL);
    }

    @Test
    void unknownModeIsRejected() {
        ModeRouter router = router(ALL_TOOLS);

        assertThatThrownBy(() -> router.resolve(List.of("BAD_MODE")))
                .isInstanceOf(DomainException.class)
                .hasMessageContaining("BAD_MODE");
    }

    @Test
    void searchFallsBackWhenWebToolsAreMissing() {
        ModeRouter router = router(Set.of("map_geocode", "map_search_places"));

        ModePlan plan = router.resolve(List.of("SMART_SEARCH"));

        assertThat(plan.searchFallback()).isTrue();
        assertThat(plan.toolNames()).containsExactly("map_geocode");
    }

    @Test
    void expertTeamUsesNoJavaToolsAndAppendsBothPrompts() {
        ModeRouter router = router(ALL_TOOLS);

        ModePlan plan = router.resolve(List.of("EXPERT_TEAM"));

        assertThat(plan.modes()).containsExactly(ChatMode.EXPERT_TEAM);
        assertThat(plan.toolNames()).isEmpty();
        assertThat(plan.thinking()).isFalse();
        assertThat(plan.travelKitAvailable()).isTrue();
        assertThat(plan.systemPrompt())
                .contains("[EXPERT_TEAM]", "expert butler prompt")
                .contains("[SMART_TRAVEL]", "travel prompt");
    }

    @Test
    void expertTeamCanStackWithSearchAndThinking() {
        ModeRouter router = router(ALL_TOOLS);

        ModePlan plan = router.resolve(List.of("SMART_SEARCH", "DEEP_THINKING", "EXPERT_TEAM"));

        assertThat(plan.thinking()).isTrue();
        assertThat(plan.model()).isEqualTo("reasoning-model");
        assertThat(plan.toolNames()).containsExactlyInAnyOrder(
                "deepseek_web_search", "deepseek_read_url", "map_geocode");
        assertThat(plan.systemPrompt()).contains("[EXPERT_TEAM]", "[SMART_TRAVEL]", "[SMART_SEARCH]");
    }

    @Test
    void expertTeamIsMutuallyExclusiveWithTravelAndKnowledge() {
        ModeRouter router = router(ALL_TOOLS);

        assertThatThrownBy(() -> router.resolve(List.of("SMART_TRAVEL", "EXPERT_TEAM")))
                .isInstanceOf(DomainException.class)
                .hasMessageContaining("不能同时开启");
        assertThatThrownBy(() -> router.resolve(List.of("EXPERT_TEAM", "KNOWLEDGE")))
                .isInstanceOf(DomainException.class)
                .hasMessageContaining("不能同时开启");
    }

    @Test
    void expertTeamTravelKitAvailabilityReflectsCatalog() {
        assertThat(router(Set.of("search_spots")).resolve(List.of("EXPERT_TEAM")).travelKitAvailable())
                .isTrue();
        assertThat(router(Set.of("weather_forecast")).resolve(List.of("EXPERT_TEAM")).travelKitAvailable())
                .isFalse();
    }

    @Test
    void travelKitAvailabilityReflectsCatalog() {
        ModeRouter router = router(Set.of("weather_forecast", "search_spots"));

        assertThat(router.resolve(List.of("SMART_TRAVEL")).travelKitAvailable()).isTrue();
        assertThat(router(Set.of("weather_forecast")).resolve(List.of("SMART_TRAVEL")).travelKitAvailable())
                .isFalse();
    }

    private static ModeRouter router(Set<String> available) {
        AppProperties properties = new AppProperties();
        properties.getAgent().setDefaultModel("default-model");

        AppProperties.Mode deep = new AppProperties.Mode();
        deep.setThinking(true);
        deep.setModel("reasoning-model");
        deep.setTools(List.of());

        AppProperties.Mode search = new AppProperties.Mode();
        search.setTools(List.of("deepseek_web_search", "deepseek_read_url", "map_geocode"));
        search.setPromptAppend("search prompt");

        AppProperties.Mode travel = new AppProperties.Mode();
        travel.setTools(List.of("map_geocode", "weather_forecast", "map_directions",
                "search_spots", "plan_itinerary", "list_covered_cities"));
        travel.setPromptAppend("travel prompt");

        properties.getAgent().getModes().put("DEEP_THINKING", deep);
        properties.getAgent().getModes().put("SMART_SEARCH", search);
        properties.getAgent().getModes().put("SMART_TRAVEL", travel);

        AppProperties.Mode expert = new AppProperties.Mode();
        expert.setTools(List.of());
        expert.setPromptAppend("expert butler prompt");
        properties.getAgent().getModes().put("EXPERT_TEAM", expert);

        ToolCatalogPort catalog = new ToolCatalogPort() {
            @Override
            public Set<String> availableToolNames() {
                return available;
            }

            @Override
            public List<AgentTool> bind(Set<String> toolNames, ToolRuntime runtime) {
                return List.of();
            }
        };
        return new ModeRouter(properties, catalog);
    }
}
