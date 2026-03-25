import numpy as np, torch, torch.nn.functional as F, json
from pathlib import Path
from app.pipelines.inference import VSLBiLSTM

ckpt   = torch.load('app/models/vsl_bilstm_best.pth', map_location='cpu')
model  = VSLBiLSTM(); model.load_state_dict(ckpt['model_state']); model.eval()
lm     = json.load(open('data/Dataset_Processed_v2/label_map.json'))
id2w   = {v:k for k,v in lm.items()}

# Tìm class_id của 'bạn'
ban_id = lm.get('bạn', None)
print(f'class_id của bạn = {ban_id}')

# Load sequence gốc và predict
seq_path = list(Path(f'data/Dataset_Processed_v2/sequences/{ban_id}').glob('*_orig.npy'))[0]
seq = np.load(seq_path).astype('float32')
logits, _ = model(torch.from_numpy(seq).unsqueeze(0))
probs = F.softmax(logits, dim=-1)[0]
top5_probs, top5_ids = probs.topk(5)
print('Top-5 predictions:')
for p, i in zip(top5_probs, top5_ids):
    print(f'  {id2w[i.item()]}: {p.item():.3f}')