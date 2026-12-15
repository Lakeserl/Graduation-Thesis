import collections
import logging
import sys
from pathlib import Path

import numpy as np
import torch

# Update sys path to allow importing from server root
sys.path.append(str(Path(__file__).resolve().parent.parent.parent))

from kaggle_train import (
    N_HAND_LANDMARKS,
    N_UPPER_BODY_POSE,
    TARGET_FRAMES,
    VSLBiLSTM,
    clean_sequence,
    interpolate_to_target_frames,
    repair_missing_hand_landmarks,
)

logger = logging.getLogger(__name__)

class AIInferenceService:
    def __init__(self, model_dir="data/Dataset_Processed"):
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        self.model_dir = Path(model_dir)
        self.models = {}
        self.label_maps = {}
        
        # User session tracking
        self.user_buffers = {}
        
    def load_model(self, region):
        if region in self.models:
            return
            
        model_path = self.model_dir / f'vsl_bilstm_{region}_best.pth'
        if not model_path.exists():
            logger.warning("Model for region %s not found at %s. Trying 'all'.", region, model_path)
            region = 'all'
            model_path = self.model_dir / f'vsl_bilstm_{region}_best.pth'
            if not model_path.exists() and not self.models:
                return

        if region not in self.models:
            ckpt = torch.load(model_path, map_location=self.device, weights_only=False)
            config = ckpt['config']
            model = VSLBiLSTM(**config).to(self.device)
            model.load_state_dict(ckpt['model_state'])
            model.eval()
            self.models[region] = model
            self.label_maps[region] = {v: k for k, v in ckpt['label_map'].items()}
            logger.info("Loaded regional model: %s", region)
            
    def get_user_session(self, user_id, region):
        if user_id not in self.user_buffers:
            self.load_model(region)
            self.user_buffers[user_id] = {
                'buffer': collections.deque(maxlen=120),
                'region': region,
                'is_signing': False,
                'calibration_frames': [],
                'fixed_skeleton_scale': None
            }
        return self.user_buffers[user_id]

    def remove_session(self, user_id):
        self.user_buffers.pop(user_id, None)

    def process_landmark_payload(self, payload):
        pose = payload.get('p')
        left = payload.get('l')
        right = payload.get('r')
        
        pose_kps = np.zeros((N_UPPER_BODY_POSE, 3), dtype=np.float32)
        if pose:
            for i in range(min(N_UPPER_BODY_POSE, len(pose))):
                pose_kps[i] = pose[i][:3]
                
        left_kps = np.zeros((N_HAND_LANDMARKS, 3), dtype=np.float32)
        if left:
            for i in range(min(N_HAND_LANDMARKS, len(left))):
                left_kps[i] = left[i][:3]
                
        right_kps = np.zeros((N_HAND_LANDMARKS, 3), dtype=np.float32)
        if right:
            for i in range(min(N_HAND_LANDMARKS, len(right))):
                right_kps[i] = right[i][:3]
                
        return np.concatenate([pose_kps, left_kps, right_kps]).flatten().astype(np.float32)

    def normalize_with_profile(self, sequence, fixed_sw):
        normalized = []
        for frame_flat in sequence:
            frame = frame_flat.reshape(-1, 3)
            ls = frame[11, :3]
            rs = frame[12, :3]
            center = (ls + rs) / 2.0
            
            sw = fixed_sw if fixed_sw and fixed_sw > 0.05 else np.linalg.norm(ls - rs)
            if sw < 1e-6:
                sw = 1.0
                
            normalized.append(((frame - center) / sw).flatten())
        return np.array(normalized, dtype=np.float32)

    def process_stream(self, user_id, payload, region='all'):
        sess = self.get_user_session(user_id, region)
        
        payloads = payload if isinstance(payload, list) else [payload]
        final_result = None
        
        for p in payloads:
            frame_vec = self.process_landmark_payload(p)
            
            if sess['fixed_skeleton_scale'] is None:
                sess['calibration_frames'].append(frame_vec)
                if len(sess['calibration_frames']) >= 10:
                    sws = []
                    for f in sess['calibration_frames']:
                        f_3d = f.reshape(-1, 3)
                        dist = np.linalg.norm(f_3d[11, :3] - f_3d[12, :3])
                        if dist > 0: sws.append(dist)
                    if sws:
                        sess['fixed_skeleton_scale'] = sum(sws) / len(sws)
                        logger.info(
                            "User %s calibrated skeleton scale: %.3f | Region: %s",
                            user_id,
                            sess['fixed_skeleton_scale'],
                            region,
                        )
                    else:
                        sess['fixed_skeleton_scale'] = 1.0
                final_result = {"status": "calibrating"}
                continue

            sess['buffer'].append(frame_vec)
            
            if len(sess['buffer']) < 15:
                continue
            
            recent = np.array(list(sess['buffer']))[-15:]
            recent_3d = recent.reshape(-1, 67, 3)
            rw, lw = recent_3d[:, 15, :], recent_3d[:, 16, :]
            rw_vel = np.linalg.norm(np.diff(rw, axis=0), axis=1).mean()
            lw_vel = np.linalg.norm(np.diff(lw, axis=0), axis=1).mean()
            
            motion = max(rw_vel, lw_vel)
            THRESHOLD_START = 0.015
            THRESHOLD_STOP = 0.005
            
            if motion > THRESHOLD_START and not sess['is_signing']:
                sess['is_signing'] = True
                while len(sess['buffer']) > 5:
                    sess['buffer'].popleft()
                final_result = {"status": "signing_started"}
                continue
                
            if sess['is_signing'] and motion < THRESHOLD_STOP and len(sess['buffer']) >= 20:
                sequence = np.array(list(sess['buffer']))
                sess['is_signing'] = False
                sess['buffer'].clear()
                
                final_result = self._run_inference(sequence, region, sess['fixed_skeleton_scale'])
                continue
                
        return final_result

    def _run_inference(self, raw_sequence, region, fixed_scale):
        if region not in self.models:
            region = 'all'
            if region not in self.models:
                return {"error": "Model not loaded"}
                
        try:
            repaired = repair_missing_hand_landmarks(np.array(raw_sequence))
            normalized = self.normalize_with_profile(repaired, fixed_scale)
            cleaned = clean_sequence(normalized)
            seq_60 = interpolate_to_target_frames(cleaned, TARGET_FRAMES)
            
            with torch.no_grad():
                tensor_seq = torch.from_numpy(seq_60).unsqueeze(0).to(self.device)
                logits, _ = self.models[region](tensor_seq)
                probs = torch.softmax(logits, dim=-1)[0]
                pred_idx = logits.argmax(-1).item()
                confidence = probs[pred_idx].item()
                
                word = self.label_maps[region].get(pred_idx, "Unknown")
                
                if word == "background" or confidence < 0.4:
                    return {"word": "", "confidence": confidence, "ignored": True}
                    
                logger.info("Inference %s: %s [%.2f]", region, word, confidence)
                return {"word": word, "confidence": confidence, "completed": True}
                
        except Exception as e:
            logger.exception("Inference error for region %s", region)
            return {"error": str(e)}
