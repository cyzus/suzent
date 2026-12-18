"""Bounded, best-effort delivery of browser preview frames and action telemetry."""

import asyncio
import time
from typing import Any

from starlette.websockets import WebSocket


class ActionBroadcaster:
    """Delivers lightweight agent action events without being overwritten by video frames."""

    def __init__(self, *client_lists: list[WebSocket]) -> None:
        self._client_lists = client_lists
        self.last_action: dict[str, Any] | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    def emit(self, event: dict[str, Any]) -> None:
        self.last_action = event
        targets: list[WebSocket] = []
        seen: set[int] = set()
        for group in self._client_lists:
            for client in group:
                ident = id(client)
                if ident not in seen:
                    seen.add(ident)
                    targets.append(client)
        if not targets:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        task = loop.create_task(self._broadcast(event, targets))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def send_recent(self, client: WebSocket, max_age_ms: int = 2500) -> None:
        action = self.last_action
        if not action:
            return
        ts = action.get("timestamp")
        if (
            isinstance(ts, (int, float))
            and int(time.time() * 1000) - int(ts) <= max_age_ms
        ):
            try:
                await asyncio.wait_for(client.send_json(action), timeout=1)
            except Exception:
                pass

    async def _broadcast(self, event: dict[str, Any], targets: list[WebSocket]) -> None:
        for client in targets:
            try:
                await asyncio.wait_for(client.send_json(event), timeout=1)
            except Exception:
                for group in self._client_lists:
                    if client in group:
                        group.remove(client)

    async def clear(self) -> None:
        self.last_action = None
        tasks = list(self._tasks)
        self._tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


class PreviewFrames:
    def __init__(self, clients: list[WebSocket]) -> None:
        self.clients = clients
        self.pending: dict[str, Any] | None = None
        self.task: asyncio.Task[None] | None = None

    def offer(self, message: dict[str, Any]) -> None:
        if not self.clients:
            return
        # Only the newest frame matters when rendering falls behind.
        self.pending = message
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._send())

    async def _send(self) -> None:
        while self.pending is not None and self.clients:
            message, self.pending = self.pending, None
            for client in list(self.clients):
                try:
                    await asyncio.wait_for(client.send_json(message), timeout=1)
                except Exception:
                    if client in self.clients:
                        self.clients.remove(client)
                    try:
                        await asyncio.wait_for(client.close(code=1013), timeout=1)
                    except Exception:
                        pass
            await asyncio.sleep(0.1)

    async def clear(self) -> None:
        self.pending = None
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.task = None
