package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Component;

@Component
public class BaiduToolGuard {

    private final ObjectMapper objectMapper;

    public BaiduToolGuard(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
    }

    /**
     * Returns a readable tool error, or null when the arguments are safe to send.
     * Baidu hangs for tens of seconds on some invalid argument shapes.
     */
    public String validate(String toolName, String input) {
        JsonNode args;
        try {
            args = objectMapper.readTree(input == null || input.isBlank() ? "{}" : input);
        } catch (Exception ex) {
            return "参数不是合法 JSON，请按工具 schema 重新调用";
        }

        if ("map_weather".equals(toolName)) {
            boolean hasDistrict = args.hasNonNull("district_id") && !args.get("district_id").asText().isBlank();
            boolean hasLocation = args.hasNonNull("location") && !args.get("location").asText().isBlank();
            if (!hasDistrict && !hasLocation) {
                return "map_weather 需要 6 位 district_id 或 location=经度,纬度；请先调用 map_geocode 获取坐标";
            }
        }
        if ("map_road_traffic".equals(toolName) && !args.hasNonNull("model")) {
            return "map_road_traffic 需要 model=road|bound|polygon|around";
        }
        if ("map_directions".equals(toolName)
                && (!args.hasNonNull("origin") || !args.hasNonNull("destination"))) {
            return "map_directions 需要 origin 与 destination";
        }
        if ("map_search_places".equals(toolName) && !args.hasNonNull("query")) {
            return "map_search_places 需要 query";
        }
        return null;
    }
}
