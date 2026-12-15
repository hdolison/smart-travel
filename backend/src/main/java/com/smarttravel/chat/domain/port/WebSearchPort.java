package com.smarttravel.chat.domain.port;

import java.util.List;

public interface WebSearchPort {

    List<WebSearchResult> search(String query, int maxResults);

    record WebSearchResult(String title, String url, String snippet, String summary,
                           String publishedAt, Integer authority) {
    }
}
