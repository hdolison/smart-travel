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
    "map_weather",
    "map_directions",
    "map_directions_matrix",
    "map_road_traffic",
    "map_ip_location",
)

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
    + HOTEL_TOOLS
    + TICKET_TOOLS
)

TRAIN_ALLOWED = frozenset(TRANSPORT_TOOLS)
ROLLINGGO_ALLOWED = frozenset(HOTEL_TOOLS + TICKET_TOOLS)


def is_baidu_allowed(name: str) -> bool:
    return bool(name) and name.startswith("map_") and name != "map_poi_extract"
