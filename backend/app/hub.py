"""Fan events out from worker threads to WebSocket clients."""

import asyncio
import threading


class EventHub:
    def __init__(self) -> None:
        self._clients: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._lock = threading.Lock()

    def subscribe(self) -> tuple[asyncio.AbstractEventLoop, asyncio.Queue]:
        client = (asyncio.get_running_loop(), asyncio.Queue())
        with self._lock:
            self._clients.add(client)
        return client

    def unsubscribe(self, client) -> None:
        with self._lock:
            self._clients.discard(client)

    def publish(self, event: dict) -> None:
        with self._lock:
            clients = list(self._clients)
        for loop, events in clients:
            try:
                loop.call_soon_threadsafe(events.put_nowait, event)
            except RuntimeError:
                pass  # that loop has closed
