package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Component;

import java.util.regex.Pattern;

@Component
public class WeatherToolGuard {

    private static final Pattern CJK = Pattern.compile("[\\u4e00-\\u9fff]");

    private final ObjectMapper objectMapper;

    public WeatherToolGuard(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
    }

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

        if ("weather_search_locations".equals(toolName)) {
            String query = text(args, "query");
            if (query.isEmpty()) {
                return "weather_search_locations 需要 query（英文城市名，如 Changsha、Shantou, China）";
            }
            if (CJK.matcher(query).find()) {
                return "weather_search_locations 的 query 必须使用英文城市名（如 Changsha、Shantou, China），"
                        + "中文城市名会查不到，请翻译后重试";
            }
            return null;
        }
        if ("weather_current".equals(toolName) || "weather_forecast".equals(toolName)) {
            Double latitude = number(args, "latitude");
            Double longitude = number(args, "longitude");
            if (latitude == null || longitude == null) {
                return toolName + " 需要数值型 latitude 与 longitude";
            }
            if (latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180) {
                return toolName + " 的 latitude 需在 -90~90、longitude 需在 -180~180";
            }
            if ("weather_forecast".equals(toolName)) {
                JsonNode daysNode = args.get("days");
                if (daysNode != null && !daysNode.isNull()) {
                    double numericDays;
                    if (daysNode.isBoolean() || daysNode.isContainerNode()) {
                        return "weather_forecast 的 days 必须是 1-16 的整数";
                    }
                    try {
                        numericDays = Double.parseDouble(daysNode.asText().trim());
                    } catch (NumberFormatException ex) {
                        return "weather_forecast 的 days 必须是 1-16 的整数";
                    }
                    if (numericDays != Math.rint(numericDays)) {
                        return "weather_forecast 的 days 必须是 1-16 的整数";
                    }
                    int days = (int) numericDays;
                    if (days < 1 || days > 16) {
                        return "weather_forecast 的 days 必须在 1-16 之间（最多 16 天预报）";
                    }
                }
            }
        }
        return null;
    }

    private static Double number(JsonNode args, String field) {
        JsonNode value = args.get(field);
        if (value == null || value.isNull() || value.isBoolean()) {
            return null;
        }
        if (value.isNumber()) {
            return value.asDouble();
        }
        if (value.isTextual()) {
            try {
                return Double.parseDouble(value.asText().trim());
            } catch (NumberFormatException ex) {
                return null;
            }
        }
        return null;
    }

    private static String text(JsonNode args, String field) {
        JsonNode value = args.get(field);
        return value == null || value.isNull() ? "" : value.asText().trim();
    }
}
