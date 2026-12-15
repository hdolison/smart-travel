package com.smarttravel.knowledge.infrastructure;

import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.DirectExchange;
import org.springframework.amqp.core.FanoutExchange;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.amqp.support.converter.Jackson2JsonMessageConverter;
import org.springframework.amqp.support.converter.MessageConverter;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
@ConditionalOnProperty(name = "app.knowledge.enabled", havingValue = "true", matchIfMissing = true)
public class RabbitKnowledgeConfig {

    public static final String EXCHANGE = "knowledge.tx";
    public static final String PARSE_QUEUE = "knowledge.parse.q";
    public static final String DELETE_QUEUE = "knowledge.delete.q";
    public static final String EVENTS_QUEUE = "knowledge.events.q";
    public static final String DLX = "knowledge.dlx";
    public static final String DLQ = "knowledge.dlq.q";

    @Bean
    public DirectExchange knowledgeExchange() {
        return new DirectExchange(EXCHANGE, true, false);
    }

    @Bean
    public FanoutExchange knowledgeDeadLetterExchange() {
        return new FanoutExchange(DLX, true, false);
    }

    @Bean
    public Queue knowledgeParseQueue() {
        return QueueBuilder.durable(PARSE_QUEUE)
                .deadLetterExchange(DLX)
                .build();
    }

    @Bean
    public Queue knowledgeDeleteQueue() {
        return QueueBuilder.durable(DELETE_QUEUE)
                .deadLetterExchange(DLX)
                .build();
    }

    @Bean
    public Queue knowledgeEventsQueue() {
        return QueueBuilder.durable(EVENTS_QUEUE).build();
    }

    @Bean
    public Queue knowledgeDeadLetterQueue() {
        return QueueBuilder.durable(DLQ).build();
    }

    @Bean
    public Binding parseBinding(Queue knowledgeParseQueue, DirectExchange knowledgeExchange) {
        return BindingBuilder.bind(knowledgeParseQueue).to(knowledgeExchange).with("parse");
    }

    @Bean
    public Binding deleteBinding(Queue knowledgeDeleteQueue, DirectExchange knowledgeExchange) {
        return BindingBuilder.bind(knowledgeDeleteQueue).to(knowledgeExchange).with("delete");
    }

    @Bean
    public Binding eventsBinding(Queue knowledgeEventsQueue, DirectExchange knowledgeExchange) {
        return BindingBuilder.bind(knowledgeEventsQueue).to(knowledgeExchange).with("event");
    }

    @Bean
    public Binding deadLetterBinding(Queue knowledgeDeadLetterQueue, FanoutExchange knowledgeDeadLetterExchange) {
        return BindingBuilder.bind(knowledgeDeadLetterQueue).to(knowledgeDeadLetterExchange);
    }

    @Bean
    public MessageConverter rabbitMessageConverter() {
        return new Jackson2JsonMessageConverter();
    }
}
