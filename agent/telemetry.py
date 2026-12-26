"""Best-effort LiveKit data-channel publisher for Voxora's live UI debug drawer.

Emits structured JSON events on topic ``voxora.telemetry`` so Phase 4's Next.js
frontend can render real-time latency waterfalls, phase transitions, difficulty
changes, transcripts, and final scorecards without polling any backend.

Gracefully becomes a no-op in ``console`` mode (where no WebRTC room exists).
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

TELEMETRY_TOPIC = "voxora.telemetry"

logger = logging.getLogger("voxora.telemetry")


class TelemetryPublisher:
    """Publishes JSON telemetry packets over a LiveKit room data channel."""

    def __init__(self, room: Any | None = None) -> None:
        self._room = room
        self._tasks: set[asyncio.Task[None]] = set()

    def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        """Schedule a fire-and-forget data packet publish if connected to a room."""
        room = self._room
        if room is None:
            return
        # Check connection state BEFORE accessing room.local_participant because
        # livekit.rtc.Room.local_participant raises before the room connects.
        if hasattr(room, "isconnected") and callable(room.isconnected) and not room.isconnected():
            return
        try:
            local = getattr(room, "local_participant", None)
        except Exception:
            return
        if local is None or not hasattr(local, "publish_data"):
            return

        envelope = {
            "type": event_type,
            "ts": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        data = json.dumps(envelope).encode("utf-8")

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        task = loop.create_task(self._publish(local, data))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _publish(self, local_participant: Any, data: bytes) -> None:
        try:
            await local_participant.publish_data(
                data,
                reliable=True,
                topic=TELEMETRY_TOPIC,
            )
        except Exception as exc:
            logger.debug("Telemetry publish skipped: %s", exc)
