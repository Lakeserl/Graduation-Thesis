from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from typing import Dict, List

router = APIRouter()


class ConnectionManager:
    def __init__(self):
        # Lưu các kết nối active: {room_id: [socket1, socket2]}
        self.rooms: Dict[str, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, room_id: str):
        await websocket.accept()
        if room_id not in self.rooms:
            self.rooms[room_id] = []
        self.rooms[room_id].append(websocket)
        print(f"📞 User joined room: {room_id}. Total: {len(self.rooms[room_id])}")

    def disconnect(self, websocket: WebSocket, room_id: str):
        if room_id in self.rooms:
            if websocket in self.rooms[room_id]:
                self.rooms[room_id].remove(websocket)
            if len(self.rooms[room_id]) == 0:
                del self.rooms[room_id]

    async def broadcast(self, message: dict, room_id: str, sender: WebSocket):
        # Gửi tin nhắn cho người còn lại trong phòng (trừ người gửi)
        if room_id in self.rooms:
            for connection in self.rooms[room_id]:
                if connection != sender:
                    await connection.send_json(message)


manager = ConnectionManager()


@router.websocket("/signaling/{room_id}")
async def websocket_signaling(websocket: WebSocket, room_id: str):
    await manager.connect(websocket, room_id)
    try:
        while True:
            # Nhận tin nhắn WebRTC (Offer, Answer, Candidate)
            data = await websocket.receive_json()

            # Chuyển tiếp tin nhắn cho peer kia
            await manager.broadcast(data, room_id, websocket)

    except WebSocketDisconnect:
        manager.disconnect(websocket, room_id)
        print(f"📞 User left room: {room_id}")