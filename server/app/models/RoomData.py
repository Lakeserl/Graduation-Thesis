from dataclasses import field, dataclass
from datetime import datetime
from typing import List, Set


@dataclass
class RoomData:
    """Room/Call Data"""
    room_id: str
    name: str
    creator_id: str
    created_at: datetime
    room_type: str = "group"
    participants: Set[str] = field(default_factory=set)
    locked: bool = False
    max_participants: int = 10

    def to_dict(self):
        return {
            "room_id": self.room_id,
            "name": self.name,
            "creator_id": self.creator_id,
            "room_type": self.room_type,
            "created_at": self.created_at.isoformat(),
            "participants": list(self.participants),
            "participant_count": len(self.participants),
            "locked": self.locked,
            "max_participants": self.max_participants
        }