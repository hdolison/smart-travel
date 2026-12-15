package com.smarttravel.shared.api;

import java.util.List;

public record PageResponse<T>(int page, int size, long total, List<T> items) {

    public static <T> PageResponse<T> of(int page, int size, long total, List<T> items) {
        return new PageResponse<>(page, size, total, items);
    }
}
