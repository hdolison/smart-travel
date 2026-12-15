package com.smarttravel.chat.application;

import com.smarttravel.chat.domain.ChatEvent;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class ThinkingStreamSplitterTest {

    @Test
    void splitsThinkingAndAnswerWithMarkersAcrossChunks() {
        ThinkingStreamSplitter splitter = new ThinkingStreamSplitter();
        List<ChatEvent> events = new ArrayList<>();

        splitter.accept("先看", events::add);
        splitter.accept("<thin", events::add);
        splitter.accept("king>推理过程</thinking>最终答案", events::add);
        splitter.finish(events::add);

        assertThat(events).containsExactly(
                new ChatEvent.Answer("先看"),
                new ChatEvent.Thinking("推理过程"),
                new ChatEvent.Answer("最终答案"));
    }

    @Test
    void unclosedThinkingIsFlushedAsThinking() {
        ThinkingStreamSplitter splitter = new ThinkingStreamSplitter();
        List<ChatEvent> events = new ArrayList<>();

        splitter.accept("before<thinking>still thinking", events::add);
        splitter.finish(events::add);

        assertThat(events).containsExactly(
                new ChatEvent.Answer("before"),
                new ChatEvent.Thinking("still thinking"));
    }

    @Test
    void plainTextIsFlushedOnFinish() {
        ThinkingStreamSplitter splitter = new ThinkingStreamSplitter();
        List<ChatEvent> events = new ArrayList<>();

        splitter.accept("普通回答 <thin", events::add);
        splitter.finish(events::add);

        assertThat(events).containsExactly(
                new ChatEvent.Answer("普通回答 "),
                new ChatEvent.Answer("<thin"));
    }

    @Test
    void answerAfterThinkingIsSeparated() {
        ThinkingStreamSplitter splitter = new ThinkingStreamSplitter();
        List<ChatEvent> events = new ArrayList<>();

        splitter.accept("<thinking>a</thinking>b<thinking>c</thinking>d", events::add);
        splitter.finish(events::add);

        assertThat(events).containsExactly(
                new ChatEvent.Thinking("a"),
                new ChatEvent.Answer("b"),
                new ChatEvent.Thinking("c"),
                new ChatEvent.Answer("d"));
    }
}
