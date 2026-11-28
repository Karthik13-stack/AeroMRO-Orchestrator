"""WebSocket hub: topic fan-out with bounded per-client queues.

telemetry.windowed drops the OLDEST message when a client is slow; lossless topics (anomaly.events,
proposal.updates) disconnect a client that overflows instead of silently losing messages.
"""
from __future__ import annotations

import asyncio
import json
from collections import deque
from typing import Any, Optional

TOPICS = ("telemetry.windowed", "anomaly.events", "proposal.updates")
LOSSY = {"telemetry.windowed"}
QUEUE_MAX = 200


class Client:
    def __init__(self, topics: set[str]):
        self.topics = topics
        self.q: deque[str] = deque()
        self.event = asyncio.Event()
        self.closed = False


class Hub:
    def __init__(self) -> None:
        self.clients: set[Client] = set()
        self.loop: Optional[asyncio.AbstractEventLoop] = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def add(self, topics: set[str]) -> Client:
        c = Client(topics)
        self.clients.add(c)
        return c

    def remove(self, c: Client) -> None:
        self.clients.discard(c)

    def publish(self, topic: str, payload: dict[str, Any]) -> None:
        msg = json.dumps({"topic": topic, "data": payload})
        for c in list(self.clients):
            if topic not in c.topics or c.closed:
                continue
            if len(c.q) >= QUEUE_MAX:
                if topic in LOSSY:
                    c.q.popleft()
                else:
                    c.closed = True  # lossless topic overflow: disconnect rather than lose data
                    c.event.set()
                    continue
            c.q.append(msg)
            c.event.set()

    def publish_threadsafe(self, topic: str, payload: dict[str, Any]) -> None:
        if self.loop is None or self.loop.is_closed():
            return
        self.loop.call_soon_threadsafe(self.publish, topic, payload)
