"""WebSocket JSON message helpers."""

import json
import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


async def send_message(websocket: Any, opcode: int, data: Any) -> None:
    """Serialize and send a timestamped opcode payload over a WebSocket."""
    try:
        msg = json.dumps({
            "op": int(opcode),
            "d": data,
            "t": datetime.now(timezone.utc).isoformat(),
        })
        await websocket.send(msg)
    except Exception as exc:
        logger.warning("Failed to send WebSocket message (op=%s): %s", opcode, exc)


async def send_error(websocket: Any, opcode: int, message: str) -> None:
    """Send an error payload over a WebSocket."""
    await send_message(websocket, opcode, {"error": message})
