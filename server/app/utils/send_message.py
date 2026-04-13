import json
from datetime import datetime


async def send_message(websocket, opcode, data):
    try:
        msg = json.dumps({"op": int(opcode), "d": data, "t": datetime.now().isoformat()})
        await websocket.send(msg)
    except:
        pass

async def send_error(websocket, opcode, message):
    await send_message(websocket, opcode, {"error": message})