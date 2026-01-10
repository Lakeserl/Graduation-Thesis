from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional
from app.config.websocket import ServerProtocol
from app.config.config import Config
from app.models.cordinate import CoordinateData


@dataclass
class UserSession:
    """User Session Data"""
    user_id: str
    session_id: str
    websocket: ServerProtocol
    authenticated: bool
    connected_at: datetime
    last_activity: datetime
    room_id: Optional[str] = None
    user_type: str = "hearing"
    username: Optional[str] = None
    user_status: str = "online"
    coordinates_buffer: List[CoordinateData] = field(default_factory=list)

    def is_expired(self, timeout: int) -> bool:
        return (datetime.now() - self.last_activity).seconds > timeout

    def update_activity(self):
        self.last_activity = datetime.now()

    def add_coordinates(self, coords: CoordinateData):
        self.coordinates_buffer.append(coords)
        if len(self.coordinates_buffer) > Config.LANDMARKS_BUFFER_SIZE:
            self.coordinates_buffer.pop(0)

    def to_dict(self):
        return {
            "user_id": self.user_id,
            "session_id": self.session_id,
            "authenticated": self.authenticated,
            "room_id": self.room_id,
            "user_type": self.user_type,
            "username": self.username,
            "user_status": self.user_status,
            "connected_at": self.connected_at.isoformat(),
            "buffer_size": len(self.coordinates_buffer)
        }