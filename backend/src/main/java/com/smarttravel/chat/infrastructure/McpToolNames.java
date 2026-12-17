package com.smarttravel.chat.infrastructure;

import java.util.Map;
import java.util.Set;

public final class McpToolNames {

    public static final Set<String> TRAIN_TOOLS = Set.of(
            "get_tickets",
            "get_interline_tickets",
            "get_train_route_stations",
            "get_station_code_of_citys");

    public static final Set<String> ROLLINGGO_TOOLS = Set.of(
            "searchHotels",
            "getHotelDetail",
            "getHotelStaticInfo",
            "getHotelSearchTags",
            "searchTicketDestinations",
            "searchTicketProducts",
            "getTicketProductDetail",
            "getTicketPriceCalendar");

    public static final Set<String> MAP_TOOLS = Set.of(
            "map_geocode",
            "map_reverse_geocode",
            "map_directions",
            "map_search_places",
            "map_place_details",
            "map_ip_location");

    public static final Set<String> WEATHER_TOOLS = Set.of(
            "weather_search_locations",
            "weather_current",
            "weather_forecast");

    private static final Map<String, String> AMAP_ALIASES = Map.ofEntries(
            Map.entry("maps_geo", "map_geocode"),
            Map.entry("maps_regeocode", "map_reverse_geocode"),
            Map.entry("maps_direction_transit_integrated", "map_directions"),
            Map.entry("maps_text_search", "map_search_places"),
            Map.entry("maps_search_detail", "map_place_details"),
            Map.entry("maps_ip_location", "map_ip_location"));

    private static final Map<String, String> WEATHER_ALIASES = Map.ofEntries(
            Map.entry("search_locations", "weather_search_locations"),
            Map.entry("get_current_weather", "weather_current"),
            Map.entry("get_weather_forecast", "weather_forecast"));

    private McpToolNames() {
    }

    public static String canonical(String name) {
        if (name == null || name.isBlank()) {
            return null;
        }
        String normalized = normalize(name);
        String mapAlias = AMAP_ALIASES.get(normalized);
        if (mapAlias != null) {
            return mapAlias;
        }
        String weatherAlias = WEATHER_ALIASES.get(normalized);
        if (weatherAlias != null) {
            return weatherAlias;
        }
        if (MAP_TOOLS.contains(normalized) || TRAIN_TOOLS.contains(normalized)
                || WEATHER_TOOLS.contains(normalized)) {
            return normalized;
        }
        return ROLLINGGO_TOOLS.contains(name) ? name : null;
    }

    public static boolean isAllowed(String name) {
        return canonical(name) != null;
    }

    public static boolean isMapTool(String name) {
        String canonical = canonical(name);
        return canonical != null && canonical.startsWith("map_");
    }

    public static boolean isWeatherTool(String name) {
        String canonical = canonical(name);
        return canonical != null && WEATHER_TOOLS.contains(canonical);
    }

    public static boolean isTrainTool(String name) {
        String canonical = canonical(name);
        return canonical != null && TRAIN_TOOLS.contains(canonical);
    }

    public static boolean isRollingGoTool(String name) {
        return name != null && ROLLINGGO_TOOLS.contains(name);
    }

    private static String normalize(String name) {
        return name.replace('-', '_');
    }
}
