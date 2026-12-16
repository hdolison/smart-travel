package com.smarttravel.chat.application;

import com.smarttravel.chat.domain.ChatMessageView;
import com.smarttravel.conversation.domain.MessageRecord;
import org.junit.jupiter.api.Test;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class ConversationHistorySelectorTest {

    @Test
    void longAssistantDoesNotEvictPreviousUserMessage() {
        String longAnswer = "长回答".repeat(8_000);
        List<ChatMessageView> history = ConversationHistorySelector.select(List.of(
                message(1, "user", "帮我规划12月20-22日从广州去长沙"),
                message(2, "assistant", longAnswer, "OK"),
                message(3, "user", "改成单程，玩 3 天"),
                message(4, "assistant", "已按单程更新", "OK")));

        assertThat(history).hasSize(4);
        assertThat(history.get(0).role()).isEqualTo("user");
        assertThat(history.get(0).content()).isEqualTo("帮我规划12月20-22日从广州去长沙");
        assertThat(history.get(1).role()).isEqualTo("assistant");
        assertThat(history.get(1).content())
                .startsWith("长回答")
                .contains("内容过长，已截断")
                .endsWith("长回答");
        assertThat(history.get(2).content()).isEqualTo("改成单程，玩 3 天");
        assertThat(history.get(3).content()).isEqualTo("已按单程更新");
    }

    @Test
    void skipsBlankStreamingErrorAndOrphanRowsAndKeepsPairs() {
        List<ChatMessageView> history = ConversationHistorySelector.select(List.of(
                message(1, "assistant", "孤立回复", "OK"),
                message(2, "user", "第一轮", "OK"),
                message(3, "assistant", "", "STREAMING"),
                message(4, "user", "第二轮", "OK"),
                message(5, "assistant", "失败内容", "ERROR"),
                message(6, "user", "第三轮", "OK"),
                message(7, "assistant", "最终回答", "OK")));

        assertThat(history).containsExactly(
                new ChatMessageView("user", "第三轮"),
                new ChatMessageView("assistant", "最终回答"));
    }

    @Test
    void keepsAtMostTenLatestCompleteTurnsWithinMessageLimit() {
        List<MessageRecord> messages = new ArrayList<>();
        for (int turn = 1; turn <= 15; turn++) {
            messages.add(message(turn * 2 - 1, "user", "问题" + turn));
            messages.add(message(turn * 2, "assistant", "回答" + turn, "OK"));
        }

        List<ChatMessageView> history = ConversationHistorySelector.select(messages);

        assertThat(history).hasSize(20);
        assertThat(history.get(0)).isEqualTo(new ChatMessageView("user", "问题6"));
        assertThat(history.get(19)).isEqualTo(new ChatMessageView("assistant", "回答15"));
    }

    @Test
    void truncatesLongMessagesByTokenBudgetWithHeadAndTail() {
        String content = "开头" + "很长的内容".repeat(5_000) + "结尾";
        String truncated = ConversationHistorySelector.truncate(content, 400);

        assertThat(truncated)
                .startsWith("开头")
                .endsWith("结尾")
                .contains("内容过长，已截断");
        assertThat(ConversationHistorySelector.estimate(truncated)).isLessThanOrEqualTo(400);
    }

    private static MessageRecord message(int seq, String role, String content) {
        return message(seq, role, content, "OK");
    }

    private static MessageRecord message(int seq, String role, String content, String status) {
        return new MessageRecord((long) seq, seq, role, content, null, List.of(),
                null, null, 0, status, LocalDateTime.now());
    }
}
