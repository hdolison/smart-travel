package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Component;

import java.util.regex.Pattern;

@Component
public class MapToolGuard {

    private static final Pattern COORD = Pattern.compile("-?\\d+(?:\\.\\d+)?,-?\\d+(?:\\.\\d+)?");

    private final ObjectMapper objectMapper;

    public MapToolGuard(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
    }

    /**
     * Returns a readable tool error, or null when the arguments match the Amap tool schema.
     * Amap returns INVALID_PARAMS for coordinates passed as place names, so reject early.
     */
    public String validate(String toolName, String input) {
        JsonNode args;
        try {
            args = objectMapper.readTree(input == null || input.isBlank() ? "{}" : input);
        } catch (Exception ex) {
            return "参数不是合法 JSON，请按工具 schema 重新调用";
        }
        if (args == null || !args.isObject()) {
            return "参数必须是 JSON 对象，请按工具 schema 重新调用";
        }

        if ("map_geocode".equals(toolName) && text(args, "address").isEmpty()) {
            return "map_geocode 需要 address";
        }
        if ("map_directions".equals(toolName)) {
            String origin = text(args, "origin");
            String destination = text(args, "destination");
            if (origin.isEmpty() || destination.isEmpty()) {
                return "map_directions 需要 origin 与 destination";
            }
            if (!COORD.matcher(origin).matches() || !COORD.matcher(destination).matches()) {
                return "map_directions 的 origin 与 destination 必须是 经度,纬度 坐标；请先调用 map_geocode 获取坐标";
            }
            if (text(args, "city").isEmpty() || text(args, "cityd").isEmpty()) {
                return "map_directions 需要 city 与 cityd（起终点城市名）";
            }
        }
        if ("map_search_places".equals(toolName) && text(args, "keywords").isEmpty()) {
            return "map_search_places 需要 keywords";
        }
        if ("map_place_details".equals(toolName) && text(args, "id").isEmpty()) {
            return "map_place_details 需要 id";
        }
        if ("map_reverse_geocode".equals(toolName) && text(args, "location").isEmpty()) {
            return "map_reverse_geocode 需要 location=经度,纬度";
        }
        if ("map_ip_location".equals(toolName) && text(args, "ip").isEmpty()) {
            return "map_ip_location 需要 ip";
        }
        return null;
    }

    private static String text(JsonNode args, String field) {
        JsonNode value = args.get(field);
        return value == null || value.isNull() ? "" : value.asText().trim();
    }
}
