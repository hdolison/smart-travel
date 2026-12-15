package com.smarttravel.knowledge.infrastructure;

import com.smarttravel.config.AppProperties;
import com.smarttravel.knowledge.domain.KnowledgeDocument;
import com.smarttravel.knowledge.domain.KnowledgePublisherPort;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.stereotype.Component;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;

@Component
public class RabbitKnowledgePublisher implements KnowledgePublisherPort {

    private static final Logger log = LoggerFactory.getLogger(RabbitKnowledgePublisher.class);
    private static final String EXCHANGE = "knowledge.tx";

    private final RabbitTemplate rabbitTemplate;

    public RabbitKnowledgePublisher(RabbitTemplate rabbitTemplate) {
        this.rabbitTemplate = rabbitTemplate;
    }

    @Override
    public void publishParse(KnowledgeDocument document, int attempt, String traceId) {
        Map<String, Object> payload = base(document, attempt, traceId);
        payload.put("v", 1);
        publish("parse", payload, "doc:" + document.id() + ":parse:" + attempt);
    }

    @Override
    public void publishDelete(KnowledgeDocument document, int attempt, String traceId) {
        Map<String, Object> payload = base(document, attempt, traceId);
        payload.put("v", 1);
        publish("delete", payload, "doc:" + document.id() + ":delete:" + attempt);
    }

    private Map<String, Object> base(KnowledgeDocument document, int attempt, String traceId) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("eventId", "doc:" + document.id() + ":task:" + attempt);
        payload.put("documentId", document.id());
        payload.put("kbId", document.kbId());
        payload.put("userId", document.userId());
        payload.put("objectKey", document.sourceObjectKey());
        payload.put("fileName", document.fileName());
        payload.put("mimeType", document.mimeType());
        payload.put("fileExt", document.fileExt());
        payload.put("fileSize", document.fileSize());
        payload.put("attempt", attempt);
        payload.put("traceId", traceId);
        return payload;
    }

    private void publish(String routingKey, Map<String, Object> payload, String id) {
        CorrelationData correlation = new CorrelationData(id);
        try {
            rabbitTemplate.convertAndSend(EXCHANGE, routingKey, payload, message -> {
                message.getMessageProperties().setDeliveryMode(MessageDeliveryMode.PERSISTENT);
                message.getMessageProperties().setContentType("application/json");
                return message;
            }, correlation);
            CorrelationData.Confirm confirm = correlation.getFuture().get(3, TimeUnit.SECONDS);
            if (!confirm.isAck()) {
                throw new IllegalStateException("RabbitMQ publisher nack: " + confirm.getReason());
            }
        } catch (Exception ex) {
            log.warn("Failed to publish knowledge {} task for {}", routingKey, id, ex);
            throw new KnowledgeQueueException("任务队列暂时不可用", ex);
        }
    }

    static AppProperties.Knowledge knowledge(AppProperties properties) {
        return properties.getKnowledge();
    }

    public static class KnowledgeQueueException extends RuntimeException {
        public KnowledgeQueueException(String message, Throwable cause) {
            super(message, cause);
        }
    }
}
