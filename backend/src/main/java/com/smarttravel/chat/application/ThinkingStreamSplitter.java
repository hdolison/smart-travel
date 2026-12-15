package com.smarttravel.chat.application;

import com.smarttravel.chat.domain.ChatEvent;
import com.smarttravel.chat.domain.ChatEventSink;

/**
 * Splits a token stream into thinking and answer channels using explicit
 * {@code <thinking>...</thinking>} markers. Markers may be split across chunks.
 */
public class ThinkingStreamSplitter {

    private static final String OPEN = "<thinking>";
    private static final String CLOSE = "</thinking>";

    private boolean thinking;
    private String pending = "";

    public void accept(String chunk, ChatEventSink sink) {
        if (chunk == null || chunk.isEmpty()) {
            return;
        }
        pending += chunk;
        boolean progress = true;
        while (progress) {
            progress = false;
            if (!thinking) {
                int open = pending.indexOf(OPEN);
                if (open >= 0) {
                    emitAnswer(pending.substring(0, open), sink);
                    pending = pending.substring(open + OPEN.length());
                    thinking = true;
                    progress = true;
                    continue;
                }
                int safe = safeLength(pending, OPEN);
                if (safe > 0) {
                    emitAnswer(pending.substring(0, safe), sink);
                    pending = pending.substring(safe);
                }
            } else {
                int close = pending.indexOf(CLOSE);
                if (close >= 0) {
                    emitThinking(pending.substring(0, close), sink);
                    pending = pending.substring(close + CLOSE.length());
                    thinking = false;
                    progress = true;
                    continue;
                }
                int safe = safeLength(pending, CLOSE);
                if (safe > 0) {
                    emitThinking(pending.substring(0, safe), sink);
                    pending = pending.substring(safe);
                }
            }
        }
    }

    public void finish(ChatEventSink sink) {
        if (pending.isEmpty()) {
            return;
        }
        if (thinking) {
            emitThinking(pending, sink);
        } else {
            emitAnswer(pending, sink);
        }
        pending = "";
    }

    private void emitThinking(String text, ChatEventSink sink) {
        if (!text.isEmpty()) {
            sink.emit(new ChatEvent.Thinking(text));
        }
    }

    private void emitAnswer(String text, ChatEventSink sink) {
        if (!text.isEmpty()) {
            sink.emit(new ChatEvent.Answer(text));
        }
    }

    private static int safeLength(String text, String marker) {
        int maxHold = Math.min(marker.length() - 1, text.length());
        for (int hold = maxHold; hold > 0; hold--) {
            if (marker.startsWith(text.substring(text.length() - hold))) {
                return text.length() - hold;
            }
        }
        return text.length();
    }
}
