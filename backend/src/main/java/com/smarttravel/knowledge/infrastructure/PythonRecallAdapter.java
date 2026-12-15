package com.smarttravel.knowledge.infrastructure;

import com.smarttravel.config.AppProperties;
import com.smarttravel.knowledge.domain.KnowledgeHit;
import com.smarttravel.knowledge.domain.KnowledgeRecall;
import com.smarttravel.knowledge.domain.KnowledgeRecallPort;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.util.List;

@Component
public class PythonRecallAdapter implements KnowledgeRecallPort {

    private final RestClient restClient;
    private final String internalToken;

    public PythonRecallAdapter(AppProperties properties, RestClient.Builder builder) {
        AppProperties.Knowledge config = properties.getKnowledge();
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout((int) config.getRecallTimeout().toMillis());
        factory.setReadTimeout((int) config.getRecallTimeout().toMillis());
        this.restClient = builder.baseUrl(config.getWorkerBaseUrl()).requestFactory(factory).build();
        this.internalToken = config.getInternalToken();
    }

    @Override
    public KnowledgeRecall recall(String userId, Long kbId, String query, int topK) {
        try {
            RecallResponse response = restClient.post()
                    .uri("/internal/recall")
                    .header("X-Internal-Token", internalToken == null ? "" : internalToken)
                    .body(new RecallRequest(userId, kbId, query, topK))
                    .retrieve()
                    .body(RecallResponse.class);
            if (response == null) {
                throw new RecallUnavailableException("知识库召回返回为空");
            }
            List<KnowledgeHit> hits = response.hits() == null ? List.of() : response.hits().stream()
                    .map(hit -> new KnowledgeHit(hit.chunkId(), hit.documentId(), hit.chunkType(),
                            hit.titlePath(), hit.pageNo(), hit.content(),
                            hit.imageKeys() == null ? List.of() : hit.imageKeys(),
                            hit.bm25Rank(), hit.vectorRank(), hit.fusionScore(), hit.rerankScore()))
                    .toList();
            return new KnowledgeRecall(hits, response.degraded());
        } catch (RecallUnavailableException ex) {
            throw ex;
        } catch (Exception ex) {
            throw new RecallUnavailableException("知识库暂时不可用", ex);
        }
    }

    private record RecallRequest(String userId, Long kbId, String query, int topK) {
    }

    private record RecallResponse(List<Hit> hits, boolean degraded) {
    }

    private record Hit(long chunkId, long documentId, String chunkType, String titlePath,
                       Integer pageNo, String content, List<String> imageKeys,
                       Integer bm25Rank, Integer vectorRank, double fusionScore,
                       Double rerankScore) {
    }

    public static class RecallUnavailableException extends RuntimeException {
        public RecallUnavailableException(String message) {
            super(message);
        }

        public RecallUnavailableException(String message, Throwable cause) {
            super(message, cause);
        }
    }
}
