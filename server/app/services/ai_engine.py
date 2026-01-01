import torch
import faiss
import pickle
import numpy as np
from collections import deque, Counter
from app.core.config import settings
from app.utils.normalization import normalize_landmarks
import sys

# Import class kiến trúc model (từ file cũ để khớp weight)
sys.path.append('.')
from train_model import SignLanguageEncoder


class SignLanguageService:
    def __init__(self):
        print("🚀 [AI Service] Đang khởi tạo...")
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

        # 1. Load Model
        self.model = SignLanguageEncoder(
            input_dim=settings.INPUT_DIM,
            hidden_dim=256,
            embedding_dim=settings.EMBEDDING_DIM
        )
        self._load_weights()
        self.model.to(self.device).eval()

        # 2. Load FAISS & Labels
        self.index = faiss.read_index(settings.INDEX_PATH)
        self._load_metadata()

        print("✅ [AI Service] Sẵn sàng hoạt động!")

    def _load_weights(self):
        try:
            ckpt = torch.load(settings.MODEL_PATH, map_location=self.device)
            if isinstance(ckpt, dict) and 'model_state_dict' in ckpt:
                self.model.load_state_dict(ckpt['model_state_dict'])
            else:
                self.model.load_state_dict(ckpt)
        except Exception as e:
            print(f"❌ Lỗi load model: {e}")

    def _load_metadata(self):
        with open(settings.METADATA_PATH, 'rb') as f:
            meta = pickle.load(f)

        self.labels_list = meta['labels']
        self.id_to_label = {}

        # Ưu tiên lấy map từ metadata
        if 'label_map' in meta:
            self.id_to_label = {v: k for k, v in meta['label_map'].items()}
        else:
            self.id_to_label = {l: str(l) for l in set(self.labels_list)}

    def predict(self, buffer_frames):
        """
        Nhận vào List 60 frames -> Trả về Text và Confidence
        """
        # Convert tensor
        seq = np.array(buffer_frames, dtype=np.float32)
        inp = torch.FloatTensor(seq).unsqueeze(0).to(self.device)

        with torch.no_grad():
            vec = self.model(inp).cpu().numpy()

        faiss.normalize_L2(vec)
        dists, idxs = self.index.search(vec, k=1)

        score = float(dists[0][0])
        label_idx = int(idxs[0][0])
        label_id = self.labels_list[label_idx]

        text = self.id_to_label.get(label_id, "Unknown")
        return text, score


# Singleton Instance
ai_service = SignLanguageService()