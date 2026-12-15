package com.smarttravel.chat.domain;

import java.util.List;

public record CitationRef(String ref, long documentId, String fileName, Integer pageNo,
                          String titlePath, String snippet, List<Long> imageAssetIds,
                          Double rerankScore) {
}
