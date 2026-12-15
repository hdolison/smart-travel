package com.smarttravel.chat.domain.port;

import com.smarttravel.chat.api.TripPlan;
import com.smarttravel.chat.domain.ChatEventSink;
import com.smarttravel.chat.domain.ChatMessageView;

import java.util.List;

public interface ExpertTeamPort {

    void stream(ExpertTeamCommand command, ChatEventSink sink);

    boolean available();

    record ExpertTeamCommand(String requestId, String traceId, String userId, String model,
                             boolean thinking, boolean searchEnabled, String systemPrompt,
                             String userMessage, TripPlan trip, List<ChatMessageView> history,
                             int deadlineSeconds) {
    }

    class ExpertTeamUnavailableException extends RuntimeException {

        public ExpertTeamUnavailableException() {
            super("多助手协作暂时不可用");
        }

        public ExpertTeamUnavailableException(String message) {
            super(message);
        }

        public ExpertTeamUnavailableException(String message, Throwable cause) {
            super(message, cause);
        }
    }
}
