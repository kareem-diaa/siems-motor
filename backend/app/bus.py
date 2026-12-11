"""In-process publish/subscribe on asyncio queues."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

QUEUE_SIZE = 600  # 10 s of data at ×60


class Bus:
    """Sends every published item to every subscriber, each with its own queue."""

    def __init__(self) -> None:
        self._queues: set[asyncio.Queue[Any]] = set()

    @contextmanager
    def subscribe(self) -> Iterator[asyncio.Queue[Any]]:
        """Receive items published while the `with` block is open."""
        queue: asyncio.Queue[Any] = asyncio.Queue(QUEUE_SIZE)
        self._queues.add(queue)
        try:
            yield queue
        finally:
            self._queues.discard(queue)

    def publish(self, item: Any) -> None:
        """Never blocks: a subscriber that falls behind loses its oldest items."""
        for queue in self._queues:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(item)
