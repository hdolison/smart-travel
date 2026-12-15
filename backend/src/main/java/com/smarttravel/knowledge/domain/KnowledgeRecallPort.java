package com.smarttravel.knowledge.domain;

import java.util.List;

public interface KnowledgeRecallPort {

    KnowledgeRecall recall(String userId, Long kbId, String query, int topK);
}
