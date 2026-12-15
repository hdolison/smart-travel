package com.smarttravel.knowledge.infrastructure;

import com.smarttravel.knowledge.application.KnowledgeEventService;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import java.util.Map;

@Component
@ConditionalOnProperty(name = "app.knowledge.enabled", havingValue = "true", matchIfMissing = true)
public class RabbitKnowledgeEventConsumer {

    private final KnowledgeEventService eventService;

    public RabbitKnowledgeEventConsumer(KnowledgeEventService eventService) {
        this.eventService = eventService;
    }

    @RabbitListener(queues = RabbitKnowledgeConfig.EVENTS_QUEUE)
    public void onEvent(Map<String, Object> payload) {
        eventService.handle(payload);
    }
}
