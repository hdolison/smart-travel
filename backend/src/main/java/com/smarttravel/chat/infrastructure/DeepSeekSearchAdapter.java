package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.smarttravel.chat.domain.port.WebSearchPort;
import com.smarttravel.config.AppProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Component
public class DeepSeekSearchAdapter implements WebSearchPort {

    private static final Logger log = LoggerFactory.getLogger(DeepSeekSearchAdapter.class);

    private final AppProperties properties;
    private final ObjectMapper objectMapper;
    private final RestClient restClient;
    private final String apiKey;
    private final String searchPath;

    public DeepSeekSearchAdapter(AppProperties properties, ObjectMapper objectMapper,
                                 RestClient.Builder builder,
                                 @Value("${DEEPSEEK_API_KEY:}") String apiKey) {
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.apiKey = apiKey == null ? "" : apiKey.trim();
        AppProperties.Search search = properties.getSearch();
        this.searchPath = search.getSearchPath();
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout((int) search.getTimeout().toMillis());
        factory.setReadTimeout((int) search.getTimeout().toMillis());
        this.restClient = builder
                .baseUrl(search.getBaseUrl())
                .requestFactory(factory)
                .build();
    }

    public boolean isConfigured() {
        return !apiKey.isBlank() && "deepseek".equalsIgnoreCase(properties.getSearch().getProvider());
    }

    @Override
    public List<WebSearchResult> search(String query, int maxResults) {
        if (!isConfigured()) {
            return List.of();
        }
        try {
            String body = restClient.post()
                    .uri(searchPath)
                    .header("Authorization", "Bearer " + apiKey)
                    .body(Map.of(
                            "query", query,
                            "count", Math.max(1, Math.min(maxResults, 10)),
                            "need_content", false))
                    .retrieve()
                    .body(String.class);
            JsonNode root = objectMapper.readTree(body == null ? "{}" : body);
            JsonNode results = root.path("results");
            if (!results.isArray()) {
                return List.of();
            }
            List<WebSearchResult> mapped = new ArrayList<>();
            for (JsonNode item : results) {
                mapped.add(new WebSearchResult(
                        item.path("title").asText(""),
                        item.path("url").asText(""),
                        item.path("snippet").asText(""),
                        item.path("summary").asText(""),
                        item.path("date").isNull() ? null : item.path("date").asText(null),
                        item.path("authority").isMissingNode() ? null : item.path("authority").asInt()));
            }
            return mapped;
        } catch (RestClientException | IllegalArgumentException ex) {
            log.warn("DeepSeek web search failed: {}", ex.getMessage());
            return List.of();
        } catch (Exception ex) {
            log.warn("DeepSeek web search parse failed", ex);
            return List.of();
        }
    }
}
