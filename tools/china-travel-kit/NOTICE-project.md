# Project usage note

China Travel Kit is used as a local read-only travel knowledge sidecar. Its data is an alpha sample (8 cities / 56 places), not live ticket inventory, weather, or navigation. The agent must say when a city or a live condition is not covered and fall back to web search / Baidu Map for live checks.

The upstream MCP server targets protocol 2025-11-25; Spring AI 1.1.2 uses MCP SDK 0.14 (2025-06-18), so this project calls the upstream HTTP API (`/search`, `/areas`, `/plan`, `/recommend`, `/prepare`, `/emergency`, `/freshness`, `/cities`) instead. The query engine and data are identical.
