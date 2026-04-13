import numpy as np


def normalize_landmarks(landmarks):
    data = np.array(landmarks, dtype=np.float32).reshape(-1, 3)
    ls = data[11]
    rs = data[12]

    center = (ls + rs) / 2
    width = np.linalg.norm(ls - rs)

    if width < 1e-6: width = 1.0

    norm = (data - center) / width
    return norm.flatten()