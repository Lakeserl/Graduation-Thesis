from dataclasses import field, dataclass
from typing import List, Dict


@dataclass
class CoordinateData:
    left_hand: List[Dict[str, float]] = field(default_factory=list)
    right_hand: List[Dict[str, float]] = field(default_factory=list)
    pose: List[Dict[str, float]] = field(default_factory=list)
    face: List[Dict[str, float]] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict):
        return cls(
            left_hand=data.get("left_hand", []),
            right_hand=data.get("right_hand", []),
            pose=data.get("pose", []),
            face=data.get("face", [])
        )