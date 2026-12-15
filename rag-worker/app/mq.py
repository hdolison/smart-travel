import json
import logging
import threading
from typing import Any

import pika
from pika.adapters.blocking_connection import BlockingChannel
from pika.exceptions import AMQPError
from pydantic import ValidationError

from .config import Settings
from .contracts import TaskMessage, event_payload
from .ingest.pipeline import IngestPipeline, PipelineError

logger = logging.getLogger(__name__)

EXCHANGE = "knowledge.tx"
PARSE_QUEUE = "knowledge.parse.q"
DELETE_QUEUE = "knowledge.delete.q"
EVENTS_QUEUE = "knowledge.events.q"
DLX = "knowledge.dlx"
DLQ = "knowledge.dlq.q"
ROUTING = {"parse": "parse", "delete": "delete"}
RETRY_DELAYS = (10, 60, 300)
MAX_ATTEMPTS = len(RETRY_DELAYS)


class RabbitConsumer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._pipeline: IngestPipeline | None = None
        self._connection: pika.BlockingConnection | None = None
        self._channel: BlockingChannel | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._connected = threading.Event()
        self._publish_lock = threading.Lock()

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def bind(self, pipeline: IngestPipeline) -> None:
        self._pipeline = pipeline

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="knowledge-consumer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        connection = self._connection
        channel = self._channel
        if connection is not None and connection.is_open and channel is not None:
            try:
                connection.add_callback_threadsafe(channel.stop_consuming)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=15)

    def publish_event(self, payload: dict[str, Any]) -> None:
        channel = self._channel
        if channel is None or channel.is_closed:
            raise AMQPError("RabbitMQ channel is not available")
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        properties = pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            message_id=str(payload.get("eventId") or ""),
        )
        with self._publish_lock:
            channel.basic_publish(EXCHANGE, "event", body, properties=properties, mandatory=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                parameters = pika.URLParameters(self._settings.rabbit_url)
                parameters.heartbeat = 30
                parameters.blocked_connection_timeout = 300
                connection = pika.BlockingConnection(parameters)
                channel = connection.channel()
                channel.confirm_delivery()
                self._declare(channel)
                channel.basic_qos(prefetch_count=1)
                channel.basic_consume(PARSE_QUEUE, on_message_callback=self._on_parse, auto_ack=False)
                channel.basic_consume(DELETE_QUEUE, on_message_callback=self._on_delete, auto_ack=False)
                self._connection = connection
                self._channel = channel
                self._connected.set()
                logger.info("RabbitMQ consumer connected")
                channel.start_consuming()
            except AMQPError as exc:
                logger.warning("RabbitMQ consumer disconnected: %s", exc)
            except Exception as exc:
                logger.exception("RabbitMQ consumer crashed: %s", exc)
            finally:
                self._connected.clear()
                self._channel = None
                try:
                    if self._connection is not None and self._connection.is_open:
                        self._connection.close()
                except Exception:
                    pass
                self._connection = None
            if not self._stop.is_set():
                self._stop.wait(5)

    def _declare(self, channel) -> None:
        channel.exchange_declare(DLX, exchange_type="fanout", durable=True)
        channel.exchange_declare(EXCHANGE, exchange_type="direct", durable=True)
        channel.queue_declare(
            PARSE_QUEUE,
            durable=True,
            arguments={"x-dead-letter-exchange": DLX},
        )
        channel.queue_bind(PARSE_QUEUE, EXCHANGE, ROUTING["parse"])
        channel.queue_declare(
            DELETE_QUEUE,
            durable=True,
            arguments={"x-dead-letter-exchange": DLX},
        )
        channel.queue_bind(DELETE_QUEUE, EXCHANGE, ROUTING["delete"])
        channel.queue_declare(EVENTS_QUEUE, durable=True)
        channel.queue_bind(EVENTS_QUEUE, EXCHANGE, "event")
        channel.queue_declare(DLQ, durable=True)
        channel.queue_bind(DLQ, DLX)
        for kind in ("parse", "delete"):
            for delay in RETRY_DELAYS:
                channel.queue_declare(
                    _retry_queue(kind, delay),
                    durable=True,
                    arguments={
                        "x-message-ttl": delay * 1000,
                        "x-dead-letter-exchange": EXCHANGE,
                        "x-dead-letter-routing-key": ROUTING[kind],
                    },
                )

    def _on_parse(self, channel, method, properties, body: bytes) -> None:
        self._handle(channel, method, body, kind="parse")

    def _on_delete(self, channel, method, properties, body: bytes) -> None:
        self._handle(channel, method, body, kind="delete")

    def _handle(self, channel, method, body: bytes, *, kind: str) -> None:
        if self._pipeline is None:
            channel.basic_nack(method.delivery_tag, requeue=True)
            return
        try:
            task = TaskMessage.model_validate_json(body)
        except ValidationError as exc:
            logger.error("Discarding malformed %s task: %s", kind, exc)
            channel.basic_nack(method.delivery_tag, requeue=False)
            return

        try:
            if kind == "parse":
                self._pipeline.process(task)
            else:
                self._pipeline.delete(task)
            channel.basic_ack(method.delivery_tag)
        except PipelineError as exc:
            self._failure(channel, method, task, kind, exc)
        except Exception as exc:
            logger.exception("Unexpected %s failure for document %s", kind, task.documentId)
            self._failure(
                channel,
                method,
                task,
                kind,
                PipelineError("INTERNAL_ERROR", f"内部错误：{exc}", retryable=True),
            )

    def _failure(self, channel, method, task: TaskMessage, kind: str,
                 error: PipelineError) -> None:
        if error.retryable and task.attempt < MAX_ATTEMPTS:
            delay = RETRY_DELAYS[min(task.attempt, len(RETRY_DELAYS) - 1)]
            retry_task = task.model_copy(update={"attempt": task.attempt + 1})
            try:
                channel.basic_publish(
                    "",
                    _retry_queue(kind, delay),
                    retry_task.model_dump_json().encode("utf-8"),
                    properties=pika.BasicProperties(
                        content_type="application/json",
                        delivery_mode=2,
                        message_id=retry_task.eventId,
                    ),
                    mandatory=True,
                )
                channel.basic_ack(method.delivery_tag)
                logger.info(
                    "Scheduled %s retry for document %s in %ss (attempt %s)",
                    kind, task.documentId, delay, retry_task.attempt,
                )
            except Exception as exc:
                logger.warning("Unable to schedule retry for document %s: %s", task.documentId, exc)
                channel.basic_nack(method.delivery_tag, requeue=True)
            return

        code = error.code if not error.retryable else "RETRY_EXHAUSTED"
        message = str(error) if not error.retryable else f"重试次数已用尽：{error}"
        payload = event_payload(
            task,
            event_type="document.failed",
            stage="FAILED",
            status="FAILED",
            message=message,
            error_code=code,
            attempt=task.attempt,
        )
        try:
            self.publish_event(payload)
            channel.basic_ack(method.delivery_tag)
        except Exception as exc:
            logger.warning("Unable to publish failure event for document %s: %s", task.documentId, exc)
            channel.basic_nack(method.delivery_tag, requeue=False)


def _retry_queue(kind: str, delay: int) -> str:
    return f"knowledge.{kind}.retry.{delay}s.q"
