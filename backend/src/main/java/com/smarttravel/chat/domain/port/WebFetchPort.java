package com.smarttravel.chat.domain.port;

public interface WebFetchPort {

    WebFetchResult fetch(String url);

    record WebFetchResult(String url, String title, String content) {
    }
}
