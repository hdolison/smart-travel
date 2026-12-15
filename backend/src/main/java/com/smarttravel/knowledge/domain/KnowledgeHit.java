package com.smarttravel.knowledge.domain;

import java.util.List;

public record KnowledgeHit(long chunkId, long documentId, String chunkType, String titlePath,
                           Integer pageNo, String content, List<String> imageKeys,
                           Integer bm25Rank, Integer vectorRank, double fusionScore,
                           Double rerankScore) {
}
