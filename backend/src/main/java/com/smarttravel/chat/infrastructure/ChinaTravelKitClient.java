package com.smarttravel.chat.infrastructure;

import com.smarttravel.config.AppProperties;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.util.List;
import java.util.StringJoiner;

@Component
public class ChinaTravelKitClient {

    private static final int MAX_RESPONSE_CHARS = 12_000;

    private final RestClient restClient;

    public ChinaTravelKitClient(AppProperties properties, RestClient.Builder builder) {
        AppProperties.ChinaTravelKit config = properties.getChinaTravelKit();
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout((int) config.getTimeout().toMillis());
        factory.setReadTimeout((int) config.getTimeout().toMillis());
        this.restClient = builder
                .baseUrl(config.getBaseUrl())
                .requestFactory(factory)
                .build();
    }

    public String cities() {
        return get("/cities", uri -> uri);
    }

    public String searchSpots(String query, String city, String category,
                              Integer month, Boolean freeOnly, Double maxHours) {
        return get("/search", uri -> {
            if (query != null && !query.isBlank()) {
                uri.queryParam("q", query);
            }
            if (city != null && !city.isBlank()) {
                uri.queryParam("city", city);
            }
            if (category != null && !category.isBlank()) {
                uri.queryParam("category", category);
            }
            if (month != null) {
                uri.queryParam("month", month);
            }
            if (Boolean.TRUE.equals(freeOnly)) {
                uri.queryParam("free", true);
            }
            if (maxHours != null) {
                uri.queryParam("max_hours", maxHours);
            }
            return uri;
        });
    }

    public String discoverAreas(String keyword, String city, String province) {
        return get("/areas", uri -> {
            if (keyword != null && !keyword.isBlank()) {
                uri.queryParam("q", keyword);
            }
            if (city != null && !city.isBlank()) {
                uri.queryParam("city", city);
            }
            if (province != null && !province.isBlank()) {
                uri.queryParam("province", province);
            }
            return uri;
        });
    }

    public String planItinerary(String city, int days, List<String> interests) {
        return get("/plan", uri -> uri
                .queryParam("city", city)
                .queryParam("days", Math.max(1, Math.min(days, 14)))
                .queryParam("interests", join(interests)));
    }

    public String recommendTrip(int travelerCount, String startDate, String endDate,
                                Integer month, Integer days, String city,
                                List<String> desiredPlaces, List<String> interests,
                                String pace, String budget, String mobility,
                                boolean children, String originCountry, String requirements) {
        return get("/recommend", uri -> {
            uri.queryParam("traveler_count", Math.max(1, Math.min(travelerCount, 20)));
            if (startDate != null && !startDate.isBlank()) {
                uri.queryParam("start_date", startDate);
            }
            if (endDate != null && !endDate.isBlank()) {
                uri.queryParam("end_date", endDate);
            }
            if (month != null) {
                uri.queryParam("month", month);
            }
            if (days != null) {
                uri.queryParam("days", days);
            }
            if (city != null && !city.isBlank()) {
                uri.queryParam("city", city);
            }
            if (desiredPlaces != null && !desiredPlaces.isEmpty()) {
                uri.queryParam("desired_places", join(desiredPlaces));
            }
            if (interests != null && !interests.isEmpty()) {
                uri.queryParam("interests", join(interests));
            }
            if (pace != null && !pace.isBlank()) {
                uri.queryParam("pace", pace);
            }
            if (budget != null && !budget.isBlank()) {
                uri.queryParam("budget", budget);
            }
            if (mobility != null && !mobility.isBlank()) {
                uri.queryParam("mobility", mobility);
            }
            if (children) {
                uri.queryParam("children", true);
            }
            if (originCountry != null && !originCountry.isBlank()) {
                uri.queryParam("origin_country", originCountry);
            }
            if (requirements != null && !requirements.isBlank()) {
                uri.queryParam("requirements", requirements);
            }
            return uri;
        });
    }

    public String prepare(String city, int month) {
        return get("/prepare", uri -> uri
                .queryParam("city", city)
                .queryParam("month", Math.max(1, Math.min(month, 12))));
    }

    public String emergency(String city) {
        return get("/emergency", uri -> uri.queryParam("city", city));
    }

    public String freshness(int days) {
        return get("/freshness", uri -> uri.queryParam("days", Math.max(1, days)));
    }

    private String get(String path, java.util.function.UnaryOperator<org.springframework.web.util.UriBuilder> customizer) {
        try {
            String body = restClient.get()
                    .uri(uriBuilder -> customizer.apply(uriBuilder.path(path)).build())
                    .retrieve()
                    .body(String.class);
            return truncate(body == null ? "{\"error\":\"empty response\"}" : body);
        } catch (RestClientException ex) {
            return "{\"error\":\"china-travel-kit unavailable: "
                    + ex.getClass().getSimpleName() + "\"}";
        }
    }

    private static String join(List<String> values) {
        if (values == null || values.isEmpty()) {
            return "";
        }
        StringJoiner joiner = new StringJoiner(",");
        values.stream().filter(v -> v != null && !v.isBlank()).forEach(joiner::add);
        return joiner.toString();
    }

    private static String truncate(String body) {
        if (body.length() <= MAX_RESPONSE_CHARS) {
            return body;
        }
        return body.substring(0, MAX_RESPONSE_CHARS) + "\n...[truncated by backend]";
    }
}
