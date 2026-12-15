package com.smarttravel.chat.infrastructure;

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

    private McpToolNames() {
    }

    public static boolean isAllowed(String name) {
        if (name == null) {
            return false;
        }
        if (name.startsWith("map_")) {
            return !"map_poi_extract".equals(name);
        }
        return TRAIN_TOOLS.contains(normalize(name)) || ROLLINGGO_TOOLS.contains(name);
    }

    public static boolean isTrainTool(String name) {
        return name != null && TRAIN_TOOLS.contains(normalize(name));
    }

    public static boolean isRollingGoTool(String name) {
        return name != null && ROLLINGGO_TOOLS.contains(name);
    }

    private static String normalize(String name) {
        return name.replace('-', '_');
    }
}
