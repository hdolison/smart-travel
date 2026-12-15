package com.smarttravel.chat.infrastructure;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.smarttravel.chat.domain.AgentTool;
import com.smarttravel.chat.domain.ChatEvent;
import com.smarttravel.chat.domain.CitationRef;
import com.smarttravel.chat.domain.ToolRuntime;
import com.smarttravel.knowledge.application.KnowledgeQueryService;
import com.smarttravel.knowledge.infrastructure.PythonRecallAdapter.RecallUnavailableException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Component
public class KnowledgeSearchToolAdapter {

    private static final Logger log = LoggerFactory.getLogger(KnowledgeSearchToolAdapter.class);
    public static final String TOOL_NAME = "knowledge_search";

    private final KnowledgeQueryService queryService;
    private final ObjectMapper objectMapper;

    public KnowledgeSearchToolAdapter(KnowledgeQueryService queryService, ObjectMapper objectMapper) {
        this.queryService = queryService;
        this.objectMapper = objectMapper;
    }

    public AgentTool tool(ToolRuntime runtime, int defaultTopK) {
        String schema = """
                {"type":"object","properties":{
                  "query":{"type":"string","description":"要在用户知识库中检索的问题或关键词"},
                  "top_k":{"type":"integer","minimum":1,"maximum":8,"description":"返回片段数量，默认 8"}
                },"required":["query"],"additionalProperties":false}
                """;
        return new AgentTool(TOOL_NAME,
                "检索当前用户的知识库，返回带引用编号 K1/K2 的文本片段与来源信息。"
                        + "回答必须只依据返回片段，并标注对应引用编号。",
                schema, (input, context) -> {
            runtime.sink().emit(new ChatEvent.ToolStarted(TOOL_NAME, summarize(input)));
            long start = System.nanoTime();
            boolean ok = false;
            try {
                JsonNode args = objectMapper.readTree(input == null || input.isBlank() ? "{}" : input);
                String query = args.path("query").asText("");
                if (query.isBlank()) {
                    return error("knowledge_search 需要 query");
                }
                int topK = args.has("top_k") ? args.path("top_k").asInt(defaultTopK) : defaultTopK;
                if (!runtime.budget().tryAcquire()) {
                    return error("工具调用次数已达上限，请基于已有信息回答");
                }
                var result = queryService.search(runtime.userId(), query,
                        Math.max(1, Math.min(topK, 8)));
                List<CitationRef> citations = result.citations().stream()
                        .map(citation -> new CitationRef(citation.ref(), citation.documentId(),
                                citation.fileName(), citation.pageNo(), citation.titlePath(),
                                citation.snippet(), citation.imageAssetIds(), citation.rerankScore()))
                        .toList();
                if (!citations.isEmpty()) {
                    runtime.sink().emit(new ChatEvent.Citations(citations));
                }
                Map<String, Object> payload = Map.of(
                        "degraded", result.degraded(),
                        "chunks", result.chunks(),
                        "message", result.chunks().isEmpty() ? "知识库中没有检索到相关内容" : "ok");
                ok = true;
                String json = objectMapper.writeValueAsString(payload);
                return json.length() <= runtime.maxResultChars()
                        ? json
                        : json.substring(0, runtime.maxResultChars());
            } catch (RecallUnavailableException ex) {
                log.warn("Knowledge recall unavailable", ex);
                return error("知识库检索暂时不可用，请说明限制，不要编造文档内容");
            } catch (Exception ex) {
                log.warn("Knowledge search tool failed", ex);
                return error("知识库检索失败，请说明限制");
            } finally {
                runtime.sink().emit(new ChatEvent.ToolFinished(
                        TOOL_NAME, ok, (System.nanoTime() - start) / 1_000_000L));
            }
        });
    }

    private String error(String message) {
        try {
            return objectMapper.writeValueAsString(Map.of("error", message));
        } catch (Exception ex) {
            return "{\"error\":\"知识库检索失败\"}";
        }
    }

    private String summarize(String input) {
        if (input == null) {
            return "";
        }
        return input.length() <= 160 ? input : input.substring(0, 160);
    }
}
