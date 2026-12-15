package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.smarttravel.chat.domain.port.WebFetchPort;
import com.smarttravel.config.AppProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.util.Map;

@Component
public class DeepSeekFetchAdapter implements WebFetchPort {

    private static final Logger log = LoggerFactory.getLogger(DeepSeekFetchAdapter.class);
    private static final int MAX_CONTENT_CHARS = 8_000;

    private final AppProperties properties;
    private final ObjectMapper objectMapper;
    private final RestClient restClient;
    private final String apiKey;
    private final String fetchPath;

    public DeepSeekFetchAdapter(AppProperties properties, ObjectMapper objectMapper,
                                RestClient.Builder builder,
                                @Value("${DEEPSEEK_API_KEY:}") String apiKey) {
        this.properties = properties;
        this.objectMapper = objectMapper;
        this.apiKey = apiKey == null ? "" : apiKey.trim();
        AppProperties.Search search = properties.getSearch();
        this.fetchPath = search.getFetchPath();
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
    public WebFetchResult fetch(String url) {
        if (!isConfigured()) {
            throw new IllegalStateException("联网抓取未配置");
        }
        String safetyError = UrlSafety.validate(url);
        if (safetyError != null) {
            throw new IllegalArgumentException(safetyError);
        }
        try {
            String body = restClient.post()
                    .uri(fetchPath)
                    .header("Authorization", "Bearer " + apiKey)
                    .body(Map.of("url", url))
                    .retrieve()
                    .body(String.class);
            JsonNode root = objectMapper.readTree(body == null ? "{}" : body);
            String content = root.path("content").asText("");
            if (content.length() > MAX_CONTENT_CHARS) {
                content = content.substring(0, MAX_CONTENT_CHARS) + "\n...[truncated]";
            }
            return new WebFetchResult(url, root.path("title").asText(""), content);
        } catch (RestClientException ex) {
            log.warn("DeepSeek fetch failed for {}: {}", url, ex.getMessage());
            throw new IllegalStateException("网页抓取失败，请更换链接", ex);
        } catch (Exception ex) {
            log.warn("DeepSeek fetch parse failed for {}", url, ex);
            throw new IllegalStateException("网页抓取结果解析失败", ex);
        }
    }
}
