"""Stream abstraction: in-process asyncio queue (default) or Kafka (optional, lazy import)."""
from __future__ import annotations

import asyncio
import json
from typing import Any, Optional, Protocol


class Stream(Protocol):
    async def publish(self, item: Any) -> None: ...
    def publish_nowait(self, item: Any) -> bool: ...
    async def get(self) -> Any: ...


class InProcessStream:
    """Bounded asyncio queue. ``publish`` back-pressures the producer only;
    ``publish_nowait`` never blocks and drops the oldest item when full."""

    def __init__(self, maxsize: int = 1000):
        self._q: asyncio.Queue[Any] = asyncio.Queue(maxsize=maxsize)
        self.dropped = 0

    async def publish(self, item: Any) -> None:
        await self._q.put(item)

    def publish_nowait(self, item: Any) -> bool:
        try:
            self._q.put_nowait(item)
            return True
        except asyncio.QueueFull:
            try:
                self._q.get_nowait()
            except asyncio.QueueEmpty:
                pass
            self.dropped += 1
            try:
                self._q.put_nowait(item)
            except asyncio.QueueFull:
                return False
            return True

    async def get(self) -> Any:
        return await self._q.get()

    def get_nowait(self) -> Any:
        return self._q.get_nowait()

    def qsize(self) -> int:
        return self._q.qsize()


class KafkaStream:
    """aiokafka-backed stream. Only constructed when KAFKA_BOOTSTRAP is set (never run in the offline test-suite)."""

    def __init__(self, bootstrap: str, topic: str, group: str = "aeromro", encode=None, decode=None):
        try:
            import aiokafka  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("KAFKA_BOOTSTRAP is set but aiokafka is not installed: pip install -r backend/requirements-optional.txt") from exc
        self.bootstrap, self.topic, self.group = bootstrap, topic, group
        self._enc = encode or (lambda x: json.dumps(x).encode())
        self._dec = decode or (lambda b: json.loads(b))
        self._producer: Optional[Any] = None
        self._consumer: Optional[Any] = None

    async def _prod(self):
        from aiokafka import AIOKafkaProducer
        if self._producer is None:
            self._producer = AIOKafkaProducer(bootstrap_servers=self.bootstrap)
            await self._producer.start()
        return self._producer

    async def publish(self, item: Any) -> None:
        await (await self._prod()).send_and_wait(self.topic, self._enc(item))

    def publish_nowait(self, item: Any) -> bool:
        asyncio.ensure_future(self.publish(item))
        return True

    async def get(self) -> Any:
        from aiokafka import AIOKafkaConsumer
        if self._consumer is None:
            self._consumer = AIOKafkaConsumer(self.topic, bootstrap_servers=self.bootstrap, group_id=self.group)
            await self._consumer.start()
        msg = await self._consumer.getone()
        return self._dec(msg.value)


def make_stream(name: str, kafka_bootstrap: str = "", maxsize: int = 1000, **kw: Any) -> Stream:
    if kafka_bootstrap:
        return KafkaStream(kafka_bootstrap, name, **kw)  # type: ignore[return-value]
    return InProcessStream(maxsize)  # type: ignore[return-value]
