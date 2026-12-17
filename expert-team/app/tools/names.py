ITINERARY_TOOLS = (
    "list_covered_cities",
    "check_data_freshness",
    "recommend_trip",
    "search_spots",
    "discover_areas",
    "plan_itinerary",
    "get_trip_preparation",
    "get_emergency_help",
)

TRANSPORT_TOOLS = (
    "get_station_code_of_citys",
    "get_tickets",
    "get_interline_tickets",
    "get_train_route_stations",
)

MAP_TOOLS = (
    "map_geocode",
    "map_directions",
    "map_ip_location",
)

AMAP_TOOL_ALIASES = {
    "maps_geo": "map_geocode",
    "maps_direction_transit_integrated": "map_directions",
    "maps_ip_location": "map_ip_location",
}

WEATHER_TOOLS = (
    "weather_search_locations",
    "weather_current",
    "weather_forecast",
)

WEATHER_TOOL_ALIASES = {
    "search_locations": "weather_search_locations",
    "get_current_weather": "weather_current",
    "get_weather_forecast": "weather_forecast",
}

HOTEL_TOOLS = (
    "searchHotels",
    "getHotelDetail",
    "getHotelStaticInfo",
    "getHotelSearchTags",
)

TICKET_TOOLS = (
    "searchTicketDestinations",
    "searchTicketProducts",
    "getTicketProductDetail",
    "getTicketPriceCalendar",
)

SEARCH_TOOLS = (
    "deepseek_web_search",
    "deepseek_read_url",
)

ALL_TRAVEL_TOOLS = (
    ITINERARY_TOOLS
    + TRANSPORT_TOOLS
    + MAP_TOOLS
    + WEATHER_TOOLS
    + HOTEL_TOOLS
    + TICKET_TOOLS
)

TRAIN_ALLOWED = frozenset(TRANSPORT_TOOLS)
ROLLINGGO_ALLOWED = frozenset(HOTEL_TOOLS + TICKET_TOOLS)


def is_amap_allowed(name: str) -> bool:
    return name in AMAP_TOOL_ALIASES
