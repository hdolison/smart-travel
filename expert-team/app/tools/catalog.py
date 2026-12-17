import logging
from dataclasses import dataclass, field

from langchain_core.tools import BaseTool

from ..config import Settings
from ..experts.definitions import EXPERT_ORDER, available_experts
from .chinatravel import ChinaTravelKitClient
from .deepseek import DeepSeekClient, build_specs as build_deepseek_specs
from .mcp import load_mcp_tools, specs_from_mcp
from .names import ALL_TRAVEL_TOOLS
from .spec import ToolSpec

log = logging.getLogger(__name__)

TRAVEL_EXPERT_IDS = tuple(expert for expert in EXPERT_ORDER if expert != "search")


@dataclass
class ToolCatalog:
    specs: dict[str, ToolSpec] = field(default_factory=dict)
    mcp_counts: dict[str, int] = field(default_factory=dict)

    @property
    def tool_names(self) -> set[str]:
        return set(self.specs)

    def components(self, model_configured: bool) -> dict[str, bool]:
        experts = set(available_experts(self.tool_names, search_enabled=True))
        result = {"model": bool(model_configured)}
        for expert_id in EXPERT_ORDER:
            result[expert_id] = expert_id in experts
        return result

    def ready(self, model_configured: bool) -> bool:
        components = self.components(model_configured)
        return components["model"] and any(components[expert_id] for expert_id in TRAVEL_EXPERT_IDS)


async def load_catalog(settings: Settings, mcp_loader=None) -> ToolCatalog:
    loader = mcp_loader or load_mcp_tools
    specs: list[ToolSpec] = []
    china = ChinaTravelKitClient(settings.china_travel_kit_url, settings.http_timeout_seconds)
    specs.extend(china.tool_specs())
    deepseek = DeepSeekClient(
        settings.deepseek_base_url,
        settings.deepseek_api_key,
        settings.http_timeout_seconds,
        provider=settings.search_provider,
    )
    specs.extend(build_deepseek_specs(deepseek))

    try:
        mcp_groups = await loader(settings)
    except Exception as exc:  # noqa: BLE001 - MCP failure must not crash startup
        log.warning("MCP loading failed: %s", type(exc).__name__)
        mcp_groups = {}
    counts: dict[str, int] = {}
    for group in ("train", "amap", "openmeteo", "rollinggo"):
        raw: dict[str, BaseTool] = (mcp_groups or {}).get(group) or {}
        group_specs = specs_from_mcp(group, raw, settings.mcp_timeout_seconds)
        counts[group] = len(group_specs)
        specs.extend(group_specs)

    deduped: dict[str, ToolSpec] = {}
    for spec in specs:
        if spec.name in deduped:
            continue
        deduped[spec.name] = spec
    return ToolCatalog(specs=deduped, mcp_counts=counts)


__all__ = ["ToolCatalog", "load_catalog", "ALL_TRAVEL_TOOLS"]
