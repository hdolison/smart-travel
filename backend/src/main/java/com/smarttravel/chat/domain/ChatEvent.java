package com.smarttravel.chat.domain;

public sealed interface ChatEvent {

    record Thinking(String text) implements ChatEvent {
    }

    record Answer(String text) implements ChatEvent {
    }

    record ToolStarted(String tool, String argsSummary, String agent) implements ChatEvent {
        public ToolStarted(String tool, String argsSummary) {
            this(tool, argsSummary, null);
        }
    }

    record ToolFinished(String tool, boolean ok, long ms, String agent) implements ChatEvent {
        public ToolFinished(String tool, boolean ok, long ms) {
            this(tool, ok, ms, null);
        }
    }

    record AgentStarted(String agent, String label, String tool, String task,
                        int index, int total) implements ChatEvent {
    }

    record AgentDelta(String agent, String channel, String text) implements ChatEvent {
    }

    record AgentFinished(String agent, String label, String tool, boolean ok,
                         String status, long ms, String output) implements ChatEvent {
    }

    record ButlerStatus(String phase, String text) implements ChatEvent {
    }

    record Citations(java.util.List<CitationRef> citations) implements ChatEvent {
    }

    record Usage(int promptTokens, int completionTokens, int reasoningTokens,
                 int totalTokens, String source) implements ChatEvent {
    }

    record Finished(String finishReason) implements ChatEvent {
    }

    record Failed(String code, String message) implements ChatEvent {
    }
}
