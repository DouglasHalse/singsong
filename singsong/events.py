from __future__ import annotations

import asyncio


class EventHub:
    """In-process fan-out for room state snapshots.

    A subscriber's queue is intentionally small: room state is a full snapshot,
    so dropping the oldest pending snapshot is always safe.
    """

    def __init__(self, max_queue: int = 8) -> None:
        self._max_queue = max_queue
        self._queues: set[asyncio.Queue[str]] = set()

    def subscribe(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=self._max_queue)
        self._queues.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self._queues.discard(queue)

    async def publish(self, data: str) -> None:
        for queue in list(self._queues):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(data)
