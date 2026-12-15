package com.smarttravel.config;

import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class OpenApiConfig {

    @Bean
    OpenAPI smartTravelOpenAPI() {
        return new OpenAPI().info(new Info()
                .title("Smart Travel Agent API")
                .version("v1")
                .description("AI travel planner with Baidu Map MCP and DeepSeek web tools"));
    }
}
