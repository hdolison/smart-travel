package com.smarttravel.chat.infrastructure;

import io.modelcontextprotocol.client.McpClient;
import io.modelcontextprotocol.client.McpSyncClient;
import io.modelcontextprotocol.client.transport.HttpClientStreamableHttpTransport;
import io.modelcontextprotocol.spec.McpSchema;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.ai.mcp.SyncMcpToolCallbackProvider;
import org.springframework.ai.tool.ToolCallbackProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.time.Duration;

@Configuration
@ConditionalOnProperty(name = "app.mcp.rollinggo.enabled", havingValue = "true")
public class RollingGoMcpConfig {

    private static final Logger log = LoggerFactory.getLogger(RollingGoMcpConfig.class);

    @Bean(destroyMethod = "closeGracefully")
    McpSyncClient rollingGoMcpClient(
            @Value("${app.mcp.rollinggo.url:https://mcp.rollinggo.cn}") String url,
            @Value("${app.mcp.rollinggo.endpoint:/mcp}") String endpoint,
            @Value("${app.mcp.rollinggo.token:}") String token) {
        if (token == null || token.isBlank()) {
            throw new IllegalStateException(
                    "ROLLINGGO_MCP_TOKEN is required when app.mcp.rollinggo.enabled=true");
        }
        var transport = HttpClientStreamableHttpTransport.builder(url)
                .endpoint(endpoint)
                .httpRequestCustomizer((builder, method, uri, body, context) ->
                        builder.header("Authorization", "Bearer " + token))
                .build();
        McpSyncClient client = McpClient.sync(transport)
                .requestTimeout(Duration.ofSeconds(30))
                .initializationTimeout(Duration.ofSeconds(20))
                .clientInfo(new McpSchema.Implementation("smart-travel-rollinggo", "1.0.0"))
                .build();
        client.initialize();
        log.info("RollingGo MCP client initialized: {}{}", url, endpoint);
        return client;
    }

    @Bean
    ToolCallbackProvider rollingGoToolCallbackProvider(McpSyncClient rollingGoMcpClient,
                                                       AgentMcpToolFilter toolFilter) {
        return SyncMcpToolCallbackProvider.builder()
                .mcpClients(rollingGoMcpClient)
                .toolFilter(toolFilter)
                .build();
    }
}
