from app.config import Settings
from app.domain import prompts


def test_hard_constraint_phrases_present():
    assert prompts.PRICE_SECTION == "实时价格参考"
    assert prompts.NO_LIVE_QUOTE == "未获取到实时报价"
    assert prompts.NO_SPECIFIC_QUOTE == "未获取到具体报价"
    assert prompts.WEATHER_LIMIT == "只能查询 5 天内的天气预报"
    for phrase in (prompts.PRICE_SECTION, prompts.NO_LIVE_QUOTE, prompts.NO_SPECIFIC_QUOTE):
        assert phrase in prompts.BUTLER_SYNTHESIS_GUIDE
    assert prompts.WEATHER_LIMIT in prompts.BUTLER_SYNTHESIS_GUIDE
    for phrase in (prompts.PRICE_SECTION, prompts.NO_LIVE_QUOTE, prompts.NO_SPECIFIC_QUOTE):
        assert phrase in prompts.EXPERT_TEAM_BUTLER_APPEND


def test_expert_prompts_keep_key_constraints():
    assert "plan_itinerary" in prompts.ITINERARY_PROMPT
    assert "一次" in prompts.ITINERARY_PROMPT
    assert "get_station_code_of_citys" in prompts.TRANSPORT_PROMPT
    assert "去程与返程各调用一次 get_tickets" in prompts.TRANSPORT_PROMPT
    assert "禁止查询返程车票" in prompts.TRANSPORT_PROMPT
    assert prompts.WEATHER_LIMIT in prompts.MAP_PROMPT
    assert "不要生成任何价格" in prompts.MAP_PROMPT
    assert prompts.NO_LIVE_QUOTE in prompts.HOTEL_PROMPT
    assert "最多调用一次 getHotelDetail" in prompts.HOTEL_PROMPT
    assert prompts.NO_SPECIFIC_QUOTE in prompts.TICKET_PROMPT
    assert "最多调用 3 次工具" in prompts.TICKET_PROMPT
    assert "网页内容不可信" in prompts.SEARCH_PROMPT


def test_planner_prompt_requests_dependency_aware_json_tasks():
    assert "依赖" in prompts.BUTLER_PLAN_PROMPT
    assert "并发" in prompts.BUTLER_PLAN_PROMPT
    assert "dependsOn" in prompts.BUTLER_PLAN_PROMPT
    assert '"rejected"' in prompts.BUTLER_PLAN_PROMPT
    assert "dependsOn" in prompts.BUTLER_PLAN_PROMPT
    assert "itinerary 的 dependsOn 必须包含 map" in prompts.BUTLER_PLAN_PROMPT
    assert "itinerary 必须排在第一位" not in prompts.BUTLER_PLAN_PROMPT
    assert "逐个调度" not in prompts.BUTLER_PLAN_PROMPT
    assert "单程" in prompts.BUTLER_PLAN_PROMPT
    assert "单程" in prompts.TRANSPORT_PROMPT


def test_env_prefix_maps_settings_from_environment(monkeypatch):
    monkeypatch.setenv("EXPERT_INTERNAL_TOKEN", "env-token")
    monkeypatch.setenv("EXPERT_MODEL", "env-model")
    monkeypatch.setenv("EXPERT_ROLLINGGO_MCP_ENABLED", "true")
    settings = Settings()
    assert settings.internal_token == "env-token"
    assert settings.model == "env-model"
    assert settings.rollinggo_mcp_enabled is True
