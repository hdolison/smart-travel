package com.smarttravel.knowledge.domain;

import java.util.List;

public record KnowledgeRecall(List<KnowledgeHit> hits, boolean degraded) {
}
