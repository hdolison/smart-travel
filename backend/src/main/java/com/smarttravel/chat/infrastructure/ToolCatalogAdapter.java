package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.smarttravel.chat.domain.AgentTool;
import com.smarttravel.chat.domain.ChatEvent;
import com.smarttravel.chat.domain.ToolRuntime;
import com.smarttravel.chat.domain.port.ToolCatalogPort;
import com.smarttravel.config.AppProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.ai.tool.ToolCallback;
import org.springframework.ai.tool.ToolCallbackProvider;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Component
public class ToolCatalogAdapter implements ToolCatalogPort {

    private static final Logger log = LoggerFactory.getLogger(ToolCatalogAdapter.class);

    private static final String WEB_SEARCH = "deepseek_web_search";
    private static final String WEB_FETCH = "deepseek_read_url";

    private static final Set<String> CHINA_TRAVEL_TOOLS = Set.of(
            "recommend_trip", "search_spots", "discover_areas", "plan_itinerary",
            "get_trip_preparation", "get_emergency_help", "check_data_freshness",
            "list_covered_cities");

    private final List<ToolCallbackProvider> mcpProviders;
    private final DeepSeekSearchAdapter webSearch;
    private final DeepSeekFetchAdapter webFetch;
    private final ChinaTravelKitClient chinaTravelKit;
    private final MapToolGuard mapToolGuard;
    private final WeatherToolGuard weatherToolGuard;
    private final KnowledgeSearchToolAdapter knowledgeSearch;
    private final AppProperties properties;
    private final ObjectMapper objectMapper;

    public ToolCatalogAdapter(List<ToolCallbackProvider> mcpProviders,
                              DeepSeekSearchAdapter webSearch,
                              DeepSeekFetchAdapter webFetch,
                              ChinaTravelKitClient chinaTravelKit,
                              MapToolGuard mapToolGuard,
                              WeatherToolGuard weatherToolGuard,
                              KnowledgeSearchToolAdapter knowledgeSearch,
                              AppProperties properties,
                              ObjectMapper objectMapper) {
        this.mcpProviders = mcpProviders;
        this.webSearch = webSearch;
        this.webFetch = webFetch;
        this.chinaTravelKit = chinaTravelKit;
        this.mapToolGuard = mapToolGuard;
        this.weatherToolGuard = weatherToolGuard;
        this.knowledgeSearch = knowledgeSearch;
        this.properties = properties;
        this.objectMapper = objectMapper;
    }

    @Override
    public Set<String> availableToolNames() {
        Set<String> names = new LinkedHashSet<>(mcpCallbacks().keySet());
        if (webSearch.isConfigured() && webFetch.isConfigured()) {
            names.add(WEB_SEARCH);
            names.add(WEB_FETCH);
        }
        names.addAll(CHINA_TRAVEL_TOOLS);
        if (properties.getKnowledge().isEnabled()) {
            names.add(KnowledgeSearchToolAdapter.TOOL_NAME);
        }
        return names;
    }

    @EventListener(ApplicationReadyEvent.class)
    void logToolCatalog() {
        Set<String> names = availableToolNames();
        log.info("Tool catalog ready: {} tools {}", names.size(), names);
        if (!webSearch.isConfigured()) {
            log.info("DEEPSEEK_API_KEY not configured; smart search degrades to Amap place tools");
        }
    }

    @Override
    public List<AgentTool> bind(Set<String> toolNames, ToolRuntime runtime) {
        Map<String, ToolCallback> mcp = mcpCallbacks();
        List<AgentTool> tools = new ArrayList<>();
        for (String name : toolNames) {
            if (mcp.containsKey(name)) {
                tools.add(mcpTool(name, mcp.get(name), runtime));
            } else if (WEB_SEARCH.equals(name) && webSearch.isConfigured()
                    && webFetch.isConfigured()) {
                tools.add(webSearchTool(runtime));
            } else if (WEB_FETCH.equals(name) && webFetch.isConfigured()
                    && webSearch.isConfigured()) {
                tools.add(webFetchTool(runtime));
            } else if (CHINA_TRAVEL_TOOLS.contains(name)) {
                AgentTool tool = chinaTravelTool(name, runtime);
                if (tool != null) {
                    tools.add(tool);
                }
            } else if (KnowledgeSearchToolAdapter.TOOL_NAME.equals(name)
                    && properties.getKnowledge().isEnabled()) {
                tools.add(knowledgeSearch.tool(runtime, properties.getKnowledge().getTopK()));
            }
        }
        return tools;
    }

    private Map<String, ToolCallback> mcpCallbacks() {
        Map<String, ToolCallback> callbacks = new LinkedHashMap<>();
        for (ToolCallbackProvider provider : mcpProviders) {
            try {
                ToolCallback[] tools = provider.getToolCallbacks();
                if (tools == null) {
                    continue;
                }
                for (ToolCallback callback : tools) {
                    String name = callback.getToolDefinition().name();
                    String canonical = McpToolNames.canonical(name);
                    if (canonical != null) {
                        callbacks.putIfAbsent(canonical, callback);
                    }
                }
            } catch (Exception ex) {
                log.warn("Unable to read MCP tools: {}", ex.getMessage());
            }
        }
        return callbacks;
    }

    private AgentTool mcpTool(String name, ToolCallback callback, ToolRuntime runtime) {
        String description = callback.getToolDefinition().description();
        if (description == null || description.isBlank()) {
            description = mcpLabel(name);
        }
        String schema = callback.getToolDefinition().inputSchema();
        if (schema == null || schema.isBlank()) {
            schema = "{\"type\":\"object\",\"properties\":{}}";
        }
        return new AgentTool(name, description, schema, (input, context) -> {
            runtime.sink().emit(new ChatEvent.ToolStarted(name, summarize(input)));
            long start = System.nanoTime();
            boolean ok = false;
            try {
                String guardError = guard(name, input);
                if (guardError != null) {
                    return toolError(guardError);
                }
                if (!runtime.budget().tryAcquire()) {
                    return toolError("工具调用次数已达上限，请基于已有信息给出结论");
                }
                String result = callback.call(input);
                ok = true;
                return truncate(result, runtime.maxResultChars());
            } catch (Exception ex) {
                log.warn("MCP tool {} failed", name, ex);
                return toolError(mcpLabel(name) + "调用失败，请说明限制或改用其他工具");
            } finally {
                runtime.sink().emit(new ChatEvent.ToolFinished(
                        name, ok, (System.nanoTime() - start) / 1_000_000L));
            }
        });
    }

    private String guard(String name, String input) {
        if (McpToolNames.isMapTool(name)) {
            return mapToolGuard.validate(name, input);
        }
        if (McpToolNames.isWeatherTool(name)) {
            return weatherToolGuard.validate(name, input);
        }
        return null;
    }

    private static String mcpLabel(String name) {
        if (McpToolNames.isTrainTool(name)) {
            return "12306 火车票工具";
        }
        if (McpToolNames.isRollingGoTool(name)) {
            return "RollingGo 酒店与门票工具";
        }
        if (McpToolNames.isWeatherTool(name)) {
            return "Open-Meteo 天气工具";
        }
        return "高德地图工具";
    }

    private AgentTool webSearchTool(ToolRuntime runtime) {
        String schema = """
                {"type":"object","properties":{
                  "query":{"type":"string","description":"要联网搜索的问题或关键词"},
                  "count":{"type":"integer","minimum":1,"maximum":10,"description":"返回条数，默认5"}
                },"required":["query"],"additionalProperties":false}
                """;
        return new AgentTool(WEB_SEARCH,
                "联网搜索公开网页，返回标题、URL、摘要与发布时间。必须把结果中的链接列在回答的参考来源中。",
                schema, (input, context) -> {
            runtime.sink().emit(new ChatEvent.ToolStarted(WEB_SEARCH, summarize(input)));
            long start = System.nanoTime();
            boolean ok = false;
            try {
                JsonNode args = objectMapper.readTree(input == null ? "{}" : input);
                String query = text(args, "query");
                if (query == null || query.isBlank()) {
                    return toolError("deepseek_web_search 需要 query");
                }
                if (!runtime.searchBudget().tryAcquire()) {
                    return toolError("联网搜索次数已达上限，请基于已有搜索结果回答或直接给出结论");
                }
                if (!runtime.budget().tryAcquire()) {
                    return toolError("工具调用次数已达上限，请基于已有信息给出结论");
                }
                int count = Math.max(1, Math.min(integer(args, "count", 5), 10));
                var results = webSearch.search(query, count);
                ok = true;
                return truncate(objectMapper.writeValueAsString(results), runtime.maxResultChars());
            } catch (Exception ex) {
                log.warn("Web search failed", ex);
                return toolError("联网搜索失败，请说明限制或换一个查询");
            } finally {
                runtime.sink().emit(new ChatEvent.ToolFinished(
                        WEB_SEARCH, ok, (System.nanoTime() - start) / 1_000_000L));
            }
        });
    }

    private AgentTool webFetchTool(ToolRuntime runtime) {
        String schema = """
                {"type":"object","properties":{
                  "url":{"type":"string","description":"要阅读的 http/https 链接"}
                },"required":["url"],"additionalProperties":false}
                """;
        return new AgentTool(WEB_FETCH,
                "阅读一个公开网页并提取正文，仅用于联网搜索返回的链接。",
                schema, (input, context) -> {
            runtime.sink().emit(new ChatEvent.ToolStarted(WEB_FETCH, summarize(input)));
            long start = System.nanoTime();
            boolean ok = false;
            try {
                JsonNode args = objectMapper.readTree(input == null ? "{}" : input);
                String url = text(args, "url");
                if (url == null || url.isBlank()) {
                    return toolError("deepseek_read_url 需要 url");
                }
                if (!runtime.fetchBudget().tryAcquire()) {
                    return toolError("网页阅读次数已达上限，请基于已有内容回答");
                }
                if (!runtime.budget().tryAcquire()) {
                    return toolError("工具调用次数已达上限，请基于已有信息给出结论");
                }
                var result = webFetch.fetch(url);
                ok = true;
                return truncate(objectMapper.writeValueAsString(result), runtime.maxResultChars());
            } catch (IllegalArgumentException ex) {
                return toolError(ex.getMessage());
            } catch (Exception ex) {
                log.warn("Web fetch failed", ex);
                return toolError("网页读取失败，请更换链接或基于搜索摘要回答");
            } finally {
                runtime.sink().emit(new ChatEvent.ToolFinished(
                        WEB_FETCH, ok, (System.nanoTime() - start) / 1_000_000L));
            }
        });
    }

    private AgentTool chinaTravelTool(String name, ToolRuntime runtime) {
        ToolSpec spec = chinaTravelSpec(name);
        if (spec == null) {
            return null;
        }
        return new AgentTool(name, spec.description(), spec.schema(), (input, context) -> {
            runtime.sink().emit(new ChatEvent.ToolStarted(name, summarize(input)));
            long start = System.nanoTime();
            boolean ok = false;
            try {
                JsonNode args = objectMapper.readTree(input == null ? "{}" : input);
                if (!runtime.budget().tryAcquire()) {
                    return toolError("工具调用次数已达上限，请基于已有信息给出结论");
                }
                String result = switch (name) {
                    case "recommend_trip" -> chinaTravelKit.recommendTrip(
                            integer(args, "traveler_count", 1),
                            text(args, "start_date"), text(args, "end_date"),
                            nullableInteger(args, "month"), nullableInteger(args, "days"),
                            text(args, "city"), stringList(args, "desired_places"),
                            stringList(args, "interests"),
                            textOrDefault(args, "pace", "balanced"),
                            textOrDefault(args, "budget", "moderate"),
                            textOrDefault(args, "mobility", "standard"),
                            bool(args, "children"), text(args, "origin_country"),
                            text(args, "requirements"));
                    case "search_spots" -> chinaTravelKit.searchSpots(
                            text(args, "keyword"), text(args, "city"), text(args, "category"),
                            nullableInteger(args, "month"), nullableBoolean(args, "free_only"),
                            nullableDouble(args, "max_hours"));
                    case "discover_areas" -> chinaTravelKit.discoverAreas(
                            text(args, "keyword"), text(args, "city"), text(args, "province"));
                    case "plan_itinerary" -> chinaTravelKit.planItinerary(
                            textOrDefault(args, "city", ""), integer(args, "days", 1),
                            stringList(args, "interests"));
                    case "get_trip_preparation" -> chinaTravelKit.prepare(
                            textOrDefault(args, "city", ""), integer(args, "month", 1));
                    case "get_emergency_help" -> chinaTravelKit.emergency(textOrDefault(args, "city", ""));
                    case "check_data_freshness" -> chinaTravelKit.freshness(integer(args, "max_age_days", 365));
                    case "list_covered_cities" -> chinaTravelKit.cities();
                    default -> toolError("未知工具");
                };
                ok = true;
                return truncate(result, runtime.maxResultChars());
            } catch (Exception ex) {
                log.warn("china-travel-kit tool {} failed", name, ex);
                return toolError("china-travel-kit 暂时不可用，请说明限制或改用联网搜索");
            } finally {
                runtime.sink().emit(new ChatEvent.ToolFinished(
                        name, ok, (System.nanoTime() - start) / 1_000_000L));
            }
        });
    }

    private ToolSpec chinaTravelSpec(String name) {
        return switch (name) {
            case "recommend_trip" -> new ToolSpec(
                    "china-travel-kit：根据人数、日期、兴趣、节奏、预算匹配已覆盖城市并生成可解释的行程草案。仅覆盖 8 城 alpha 数据。",
                    """
                    {"type":"object","properties":{
                      "traveler_count":{"type":"integer","minimum":1,"maximum":20},
                      "start_date":{"type":"string"},"end_date":{"type":"string"},
                      "month":{"type":"integer","minimum":1,"maximum":12},
                      "days":{"type":"integer","minimum":1,"maximum":14},
                      "city":{"type":"string"},
                      "desired_places":{"type":"array","items":{"type":"string"}},
                      "interests":{"type":"array","items":{"type":"string"}},
                      "pace":{"enum":["relaxed","balanced","full"]},
                      "budget":{"enum":["budget","moderate","comfortable"]},
                      "mobility":{"enum":["standard","reduced"]},
                      "children":{"type":"boolean"},
                      "origin_country":{"type":"string"},"requirements":{"type":"string"}
                    },"additionalProperties":false}
                    """);
            case "search_spots" -> new ToolSpec(
                    "china-travel-kit：搜索已覆盖城市的景点样本，返回来源、核验日期、票价/预约提示（未知为 null）。",
                    """
                    {"type":"object","properties":{
                      "keyword":{"type":"string"},"city":{"type":"string"},"category":{"type":"string"},
                      "month":{"type":"integer","minimum":1,"maximum":12},
                      "free_only":{"type":"boolean"},"max_hours":{"type":"number","minimum":0}
                    },"additionalProperties":false}
                    """);
            case "discover_areas" -> new ToolSpec(
                    "china-travel-kit：查询住宿区域与景点街区，不包含居民隐私数据。",
                    """
                    {"type":"object","properties":{
                      "keyword":{"type":"string"},"city":{"type":"string"},"province":{"type":"string"}
                    },"additionalProperties":false}
                    """);
            case "plan_itinerary" -> new ToolSpec(
                    "china-travel-kit：按城市与天数生成规则化行程草案；天气需另查天气工具，路线/实时营业状态需另查高德地图。",
                    """
                    {"type":"object","properties":{
                      "city":{"type":"string"},
                      "days":{"type":"integer","minimum":1,"maximum":14},
                      "interests":{"type":"array","items":{"type":"string"}}
                    },"required":["city"],"additionalProperties":false}
                    """);
            case "get_trip_preparation" -> new ToolSpec(
                    "china-travel-kit：按城市与月份返回穿衣、装备、季节风险和交通准备建议；不是实时天气。",
                    """
                    {"type":"object","properties":{
                      "city":{"type":"string"},
                      "month":{"type":"integer","minimum":1,"maximum":12}
                    },"required":["city","month"],"additionalProperties":false}
                    """);
            case "get_emergency_help" -> new ToolSpec(
                    "china-travel-kit：返回带来源的应急电话与双语使用提示；不替代官方应急服务。",
                    """
                    {"type":"object","properties":{"city":{"type":"string"}},
                     "required":["city"],"additionalProperties":false}
                    """);
            case "check_data_freshness" -> new ToolSpec(
                    "china-travel-kit：列出未核验或过期记录，回答时必须避免把旧数据当实时信息。",
                    """
                    {"type":"object","properties":{
                      "max_age_days":{"type":"integer","minimum":1}
                    },"additionalProperties":false}
                    """);
            case "list_covered_cities" -> new ToolSpec(
                    "china-travel-kit：列出当前 alpha 数据覆盖的城市；未覆盖城市不要编造景点数据。",
                    """
                    {"type":"object","properties":{},"additionalProperties":false}
                    """);
            default -> null;
        };
    }

    private String toolError(String message) {
        try {
            return objectMapper.writeValueAsString(Map.of("error", message));
        } catch (Exception ex) {
            return "{\"error\":\"tool error\"}";
        }
    }

    private static String summarize(String input) {
        if (input == null) {
            return "";
        }
        String compact = input.replaceAll("\\s+", " ").trim();
        return compact.length() <= 200 ? compact : compact.substring(0, 200);
    }

    private static String truncate(String value, int maxChars) {
        if (value == null) {
            return "";
        }
        int max = maxChars > 0 ? maxChars : 8000;
        return value.length() <= max ? value : value.substring(0, max) + "\n...[truncated by backend]";
    }

    private static String text(JsonNode node, String field) {
        JsonNode value = node.get(field);
        return value == null || value.isNull() ? null : value.asText();
    }

    private static String textOrDefault(JsonNode node, String field, String fallback) {
        String value = text(node, field);
        return value == null || value.isBlank() ? fallback : value;
    }

    private static int integer(JsonNode node, String field, int fallback) {
        JsonNode value = node.get(field);
        return value == null || !value.isNumber() ? fallback : value.asInt();
    }

    private static Integer nullableInteger(JsonNode node, String field) {
        JsonNode value = node.get(field);
        return value == null || !value.isNumber() ? null : value.asInt();
    }

    private static Double nullableDouble(JsonNode node, String field) {
        JsonNode value = node.get(field);
        return value == null || !value.isNumber() ? null : value.asDouble();
    }

    private static Boolean nullableBoolean(JsonNode node, String field) {
        JsonNode value = node.get(field);
        return value == null || !value.isBoolean() ? null : value.asBoolean();
    }

    private static boolean bool(JsonNode node, String field) {
        JsonNode value = node.get(field);
        return value != null && value.asBoolean(false);
    }

    private static List<String> stringList(JsonNode node, String field) {
        JsonNode value = node.get(field);
        if (value == null || !value.isArray()) {
            return List.of();
        }
        List<String> result = new ArrayList<>();
        value.forEach(item -> {
            if (item.isTextual() && !item.asText().isBlank()) {
                result.add(item.asText());
            }
        });
        return result;
    }

    private record ToolSpec(String description, String schema) {
    }
}
