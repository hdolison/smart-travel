package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class WeatherToolGuardTest {

    private final WeatherToolGuard guard = new WeatherToolGuard(new ObjectMapper());

    @Test
    void searchLocationsRequiresEnglishQuery() {
        assertThat(guard.validate("weather_search_locations", "{}")).isNotNull();
        assertThat(guard.validate("weather_search_locations", "{\"query\":\"长沙\"}"))
                .contains("英文城市名");
        assertThat(guard.validate("weather_search_locations", "{\"query\":\"Changsha\"}"))
                .isNull();
    }

    @Test
    void forecastValidatesCoordinatesAndDays() {
        assertThat(guard.validate("weather_forecast", "{\"latitude\":28.2}")).isNotNull();
        assertThat(guard.validate("weather_forecast", "{\"latitude\":91,\"longitude\":112}"))
                .contains("-90~90");
        assertThat(guard.validate("weather_forecast",
                "{\"latitude\":28.1987,\"longitude\":112.9709,\"days\":17}"))
                .contains("1-16");
        assertThat(guard.validate("weather_forecast",
                "{\"latitude\":28.1987,\"longitude\":112.9709,\"days\":2.5}"))
                .contains("整数");
        assertThat(guard.validate("weather_forecast",
                "{\"latitude\":28.1987,\"longitude\":112.9709,\"days\":16}"))
                .isNull();
    }

    @Test
    void toolNamesMapOpenMeteoToolsAndIgnoreRemovedAmapWeather() {
        assertThat(McpToolNames.canonical("search_locations")).isEqualTo("weather_search_locations");
        assertThat(McpToolNames.canonical("get_weather_forecast")).isEqualTo("weather_forecast");
        assertThat(McpToolNames.canonical("maps_weather")).isNull();
        assertThat(McpToolNames.canonical("get_historical_weather")).isNull();
        assertThat(McpToolNames.isWeatherTool("weather_forecast")).isTrue();
        assertThat(McpToolNames.isMapTool("weather_forecast")).isFalse();
    }
}
