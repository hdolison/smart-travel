package com.smarttravel.chat.application;

import com.knuddels.jtokkit.Encodings;
import com.knuddels.jtokkit.api.Encoding;
import com.knuddels.jtokkit.api.EncodingType;
import com.smarttravel.chat.domain.ChatMessageView;
import com.smarttravel.conversation.domain.MessageRecord;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

public final class ConversationHistorySelector {

    public static final int CANDIDATE_LIMIT = 100;

    private static final int MAX_MESSAGES = 20;
    private static final int TOKEN_BUDGET = 6_000;
    private static final int MAX_MESSAGE_TOKENS = 1_600;
    private static final String TRUNCATED_MARKER = "\n…[内容过长，已截断]…\n";
    private static final Encoding TOKEN_ENCODING =
            Encodings.newDefaultEncodingRegistry().getEncoding(EncodingType.CL100K_BASE);

    private ConversationHistorySelector() {
    }

    public static List<ChatMessageView> select(List<MessageRecord> messages) {
        if (messages == null || messages.isEmpty()) {
            return List.of();
        }
        List<Turn> turns = collectCompleteTurns(messages);
        List<Turn> picked = new ArrayList<>();
        int usedTokens = 0;
        int messageCount = 0;
        for (int i = turns.size() - 1; i >= 0; i--) {
            Turn turn = turns.get(i);
            String user = truncate(turn.user(), MAX_MESSAGE_TOKENS);
            String assistant = truncate(turn.assistant(), MAX_MESSAGE_TOKENS);
            int tokens = estimate(user) + estimate(assistant);
            if (!picked.isEmpty()) {
                if (messageCount + 2 > MAX_MESSAGES || usedTokens + tokens > TOKEN_BUDGET) {
                    break;
                }
            }
            picked.add(new Turn(user, assistant));
            usedTokens += tokens;
            messageCount += 2;
        }
        Collections.reverse(picked);

        List<ChatMessageView> result = new ArrayList<>(messageCount);
        for (Turn turn : picked) {
            result.add(new ChatMessageView("user", turn.user()));
            result.add(new ChatMessageView("assistant", turn.assistant()));
        }
        return result;
    }

    private static List<Turn> collectCompleteTurns(List<MessageRecord> messages) {
        List<Turn> turns = new ArrayList<>();
        Turn current = null;
        for (MessageRecord message : messages) {
            if (message == null) {
                continue;
            }
            if ("user".equals(message.role())) {
                current = null;
                String content = message.content();
                if (content != null && !content.isBlank()) {
                    current = new Turn(content, null);
                }
            } else if ("assistant".equals(message.role())) {
                if (current == null) {
                    continue;
                }
                if (!isFinalAssistant(message)) {
                    current = null;
                    continue;
                }
                turns.add(new Turn(current.user(), message.content()));
                current = null;
            }
        }
        return turns;
    }

    private static boolean isFinalAssistant(MessageRecord message) {
        String content = message.content();
        if (content == null || content.isBlank()) {
            return false;
        }
        String status = message.status();
        return status == null || "OK".equalsIgnoreCase(status);
    }

    static String truncate(String content, int maxTokens) {
        if (content == null || estimate(content) <= maxTokens) {
            return content == null ? "" : content;
        }
        int available = Math.max(64, maxTokens - estimate(TRUNCATED_MARKER));
        int headBudget = available * 2 / 3;
        int tailBudget = available - headBudget;
        int headEnd = maxPrefixEnd(content, headBudget);
        int tailLimit = content.length() - headEnd;
        int tailLength = maxSuffixLength(content, tailBudget, tailLimit);
        String result = content.substring(0, headEnd) + TRUNCATED_MARKER
                + content.substring(content.length() - tailLength);
        while (estimate(result) > maxTokens && tailLength > 0) {
            tailLength = Math.max(0, tailLength - Math.max(1, tailLength / 10));
            result = content.substring(0, headEnd) + TRUNCATED_MARKER
                    + content.substring(content.length() - tailLength);
        }
        return result;
    }

    private static int maxPrefixEnd(String content, int budget) {
        int low = 0;
        int high = content.length();
        while (low < high) {
            int mid = (low + high + 1) >>> 1;
            if (estimate(content.substring(0, mid)) <= budget) {
                low = mid;
            } else {
                high = mid - 1;
            }
        }
        return low;
    }

    private static int maxSuffixLength(String content, int budget, int limit) {
        int low = 0;
        int high = Math.max(0, limit);
        while (low < high) {
            int mid = (low + high + 1) >>> 1;
            if (estimate(content.substring(content.length() - mid)) <= budget) {
                low = mid;
            } else {
                high = mid - 1;
            }
        }
        return low;
    }

    static int estimate(String text) {
        if (text == null || text.isEmpty()) {
            return 0;
        }
        return TOKEN_ENCODING.countTokens(text);
    }

    private record Turn(String user, String assistant) {
    }
}
