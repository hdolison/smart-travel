package com.smarttravel.chat.domain;

import java.util.concurrent.atomic.AtomicInteger;

public final class ToolBudget {

    private final int max;
    private final AtomicInteger used = new AtomicInteger();

    public ToolBudget(int max) {
        this.max = Math.max(1, max);
    }

    public boolean tryAcquire() {
        while (true) {
            int current = used.get();
            if (current >= max) {
                return false;
            }
            if (used.compareAndSet(current, current + 1)) {
                return true;
            }
        }
    }

    public int used() {
        return used.get();
    }

    public int max() {
        return max;
    }
}
