import torch
import numpy as np
import faiss
import pickle
from collections import deque, Counter
from app.config import settings
from app.model import SignLanguageEncoder

class RecognitionEngine:
    def __init__(self):
        print("🚀 Khởi tạo Engine...")
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

        self.model = SignLanguageEncoder(settings.INPUT_DIM, hidden_dim=256, embedding_dim=settings.EMBEDDING_DIM)
        checkpoint = torch.load(settings.MODEL_PATH, map_location=self.device)
        if isinstance(checkpoint, dict) and 'model_state_dict' in checkpoint:
            self.model.load_state_dict(checkpoint['model_state_dict'])
        else:
            self.model.load_state_dict(checkpoint)
        self.model.to(self.device).eval()

        self.index = faiss.read_index(settings.INDEX_PATH)
        with open(settings.METADATA_PATH, 'rb') as f:
            meta = pickle.load(f)

        self.labels = meta['labels']
        self.label_map = meta.get('label_map', {})
        self.id_to_text = {v: k for k, v in self.label_map.items()} if self.label_map else {}

        self.buffer = deque(maxlen=settings.SEQUENCE_LENGTH)
        self.history = deque(maxlen=5)

        print(f"✅ Engine Sẵn sàng! (Label Map: {len(self.id_to_text)} từ)")

    def normalize(self, frame):
        data = frame.reshape(-1, 3)
        ls, rs = data[11], data[12]
        center = (ls + rs) / 2
        width = np.linalg.norm(ls - rs)
        if width < 1e-6: width = 1.0
        return ((data - center) / width).flatten()

    def process(self, raw_landmarks):
        self.buffer.append(self.normalize(np.array(raw_landmarks)))

        if len(self.buffer) < settings.SEQUENCE_LENGTH:
            return None, 0.0

        seq = np.array(list(self.buffer), dtype=np.float32)
        tensor = torch.FloatTensor(seq).unsqueeze(0).to(self.device)

        with torch.no_grad():
            vector = self.model(tensor).cpu().numpy()

        faiss.normalize_L2(vector)
        dists, idxs = self.index.search(vector, k=1)

        score = float(dists[0][0])
        label_id = self.labels[idxs[0][0]]

        if score > settings.CONFIDENCE_THRESHOLD:
            self.history.append(label_id)
        else:
            self.history.append(-1)

        counts = Counter(self.history)
        top_label, count = counts.most_common(1)[0]

        if top_label != -1 and count >= 3:
            text = self.id_to_text.get(top_label, f"Class {top_label}")
            return text, score

        return None, score