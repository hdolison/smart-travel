from dataclasses import dataclass

from ..domain.prompts import (
    HOTEL_PROMPT,
    ITINERARY_PROMPT,
    MAP_PROMPT,
    SEARCH_PROMPT,
    TICKET_PROMPT,
    TRANSPORT_PROMPT,
    WEATHER_PROMPT,
)
from ..tools.names import (
    HOTEL_TOOLS,
    ITINERARY_TOOLS,
    MAP_TOOLS,
    SEARCH_TOOLS,
    TICKET_TOOLS,
    TRANSPORT_TOOLS,
    WEATHER_TOOLS,
)


@dataclass(frozen=True)
class ExpertDef:
    id: str
    pseudo_tool: str
    label: str
    system_prompt: str
    tools: tuple[str, ...]
    source: str
    timeout_kind: str = "default"


EXPERT_DEFS: dict[str, ExpertDef] = {
    "itinerary": ExpertDef(
        id="itinerary",
        pseudo_tool="expert_itinerary",
        label="行程助手",
        system_prompt=ITINERARY_PROMPT,
        tools=ITINERARY_TOOLS,
        source="china-travel-kit",
    ),
    "transport": ExpertDef(
        id="transport",
        pseudo_tool="expert_transport",
        label="车票助手",
        system_prompt=TRANSPORT_PROMPT,
        tools=TRANSPORT_TOOLS,
        source="train-mcp",
    ),
    "map": ExpertDef(
        id="map",
        pseudo_tool="expert_map",
        label="交通助手",
        system_prompt=MAP_PROMPT,
        tools=MAP_TOOLS,
        source="amap-mcp",
    ),
    "weather": ExpertDef(
        id="weather",
        pseudo_tool="expert_weather",
        label="天气助手",
        system_prompt=WEATHER_PROMPT,
        tools=WEATHER_TOOLS,
        source="openmeteo-mcp",
    ),
    "hotel": ExpertDef(
        id="hotel",
        pseudo_tool="expert_hotel",
        label="酒店助手",
        system_prompt=HOTEL_PROMPT,
        tools=HOTEL_TOOLS,
        source="rollinggo-mcp",
    ),
    "ticket": ExpertDef(
        id="ticket",
        pseudo_tool="expert_ticket",
        label="门票助手",
        system_prompt=TICKET_PROMPT,
        tools=TICKET_TOOLS,
        source="rollinggo-mcp",
    ),
    "search": ExpertDef(
        id="search",
        pseudo_tool="expert_search",
        label="搜索助手",
        system_prompt=SEARCH_PROMPT,
        tools=SEARCH_TOOLS,
        source="deepseek",
        timeout_kind="search",
    ),
}

EXPERT_ORDER = tuple(EXPERT_DEFS)


def available_experts(tool_names: set[str], search_enabled: bool) -> list[str]:
    available: list[str] = []
    for expert_id in EXPERT_ORDER:
        definition = EXPERT_DEFS[expert_id]
        if expert_id == "search":
            if not search_enabled:
                continue
            if not all(name in tool_names for name in definition.tools):
                continue
        elif not any(name in tool_names for name in definition.tools):
            continue
        available.append(expert_id)
    return available
