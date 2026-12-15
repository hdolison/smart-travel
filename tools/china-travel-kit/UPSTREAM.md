# Upstream

This directory vendors the open-source China Travel Kit / 华行志 project.

- Source: https://github.com/tczyliu/china-travel-kit
- Commit: 81cf3194cc8a2bfcf275f1525fc49be88a39d628
- Version: 0.5.0 Alpha
- Code license: MIT (see LICENSE)
- Data license: CC BY-SA 4.0 (see DATA_LICENSE.md)
- Brand note: this project is not the official Huaxingzhi distribution; see TRADEMARKS.md in the upstream repo.

We run it as a local read-only HTTP sidecar (`python -m china_travel_kit serve`) and expose its query engine as agent tools. The upstream MCP server targets MCP 2025-11-25, which Spring AI 1.1.2's MCP SDK 0.14 does not support; the HTTP API uses the same engine.
