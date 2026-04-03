import os
import sys
import json
import time
import logging
import argparse
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import Dataset, DataLoader
from torch.optim import AdamW
from torch.optim.lr_scheduler import CosineAnnealingLR

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
    ]
)
logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# Config
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class TrainConfig:
    # Region
    region          : str   = 'bac'         # 'bac' | 'nam' | 'trung'

    # Paths
    data_path       : str   = 'data/Dataset_Processed_v3'
    output_dir      : str   = 'app/models'

    # Model architecture (giữ nguyên từ v2)
    input_dim       : int   = 201
    hidden_dim      : int   = 256
    num_layers      : int   = 3
    dropout         : float = 0.3
    attention_dim   : int   = 128
    # num_classes lấy từ label_map (tự động)

    # Training
    batch_size      : int   = 64
    num_epochs      : int   = 80
    learning_rate   : float = 3e-4
    weight_decay    : float = 1e-4
    label_smoothing : float = 0.1
    grad_clip       : float = 1.0

    # Scheduler: CosineAnnealingLR
    eta_min         : float = 1e-6

    # Early stopping
    patience        : int   = 15
    min_delta       : float = 1e-4

    # DataLoader
    num_workers     : int   = 2
    pin_memory      : bool  = True

    # Misc
    seed            : int   = 42
    log_every       : int   = 50       # log mỗi N batches


# ══════════════════════════════════════════════════════════════════════════════
# Model (giữ nguyên từ v2 — phải giống inference.py)
# ══════════════════════════════════════════════════════════════════════════════

class AttentionLayer(nn.Module):
    def __init__(self, hidden_dim: int, attention_dim: int):
        super().__init__()
        self.W = nn.Linear(hidden_dim * 2, attention_dim, bias=False)
        self.v = nn.Linear(attention_dim, 1, bias=False)

    def forward(self, lstm_out: torch.Tensor):
        # lstm_out: (batch, seq, hidden*2)
        score   = self.v(torch.tanh(self.W(lstm_out)))       # (batch, seq, 1)
        weights = torch.softmax(score, dim=1)                 # (batch, seq, 1)
        context = (weights * lstm_out).sum(dim=1)             # (batch, hidden*2)
        return context, weights.squeeze(-1)                   # (batch, hidden*2), (batch, seq)


class VSLBiLSTM(nn.Module):
    def __init__(self, input_dim=201, hidden_dim=256, num_layers=3,
                 num_classes=490, dropout=0.3, attention_dim=128):
        super().__init__()
        self.input_proj = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
        )
        self.lstm = nn.LSTM(
            input_size  = hidden_dim,
            hidden_size = hidden_dim,
            num_layers  = num_layers,
            batch_first = True,
            bidirectional = True,
            dropout     = dropout if num_layers > 1 else 0.0,
        )
        self.attention  = AttentionLayer(hidden_dim, attention_dim)
        self.classifier = nn.Sequential(
            nn.LayerNorm(hidden_dim * 2),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim * 2, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout * 0.5),
            nn.Linear(hidden_dim, num_classes),
        )

    def forward(self, x: torch.Tensor):
        # x: (batch, seq=120, input_dim=201)
        x               = self.input_proj(x)              # (batch, 120, hidden)
        lstm_out, _     = self.lstm(x)                    # (batch, 120, hidden*2)
        context, attn_w = self.attention(lstm_out)        # (batch, hidden*2), (batch, 120)
        logits          = self.classifier(context)        # (batch, num_classes)
        return logits, attn_w


# ══════════════════════════════════════════════════════════════════════════════
# Dataset
# ══════════════════════════════════════════════════════════════════════════════

class VSLDataset(Dataset):
    """
    Load sequences từ metadata_{split}_{region}.json.
    Trả về (sequence, label_id_regional).
    """

    def __init__(self, samples: List[Dict], data_path: str,
                 bg_class_id: int, label_map: Dict = None, augment: bool = False):
        self.samples     = samples
        self.data_path   = Path(data_path)
        self.bg_class_id = bg_class_id
        self.label_map   = label_map or {}
        self.augment     = augment

        # Validate nhanh
        valid = []
        for s in samples:
            seq_path = self.data_path / s['sequence_path']
            if seq_path.exists():
                valid.append(s)
        if len(valid) < len(samples):
            logger.warning(f"⚠️  {len(samples)-len(valid)} sequences không tìm thấy, bỏ qua")
        self.samples = valid

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx: int):
        sample = self.samples[idx]
        seq_path = self.data_path / sample['sequence_path']

        try:
            seq = np.load(seq_path).astype(np.float32)   # (120, 201)
        except Exception as e:
            logger.error(f"Load error {seq_path}: {e}")
            seq = np.zeros((120, 201), dtype=np.float32)

        label = sample.get('label_id_regional')
        if label is None:
            word  = sample.get('word_normalized') or sample.get('word_clean') or sample.get('word', '')
            label = self.label_map.get(word, self.bg_class_id)

        seq_tensor   = torch.from_numpy(seq)              # (120, 201)
        label_tensor = torch.tensor(label, dtype=torch.long)
        return seq_tensor, label_tensor

    @staticmethod
    def collate_fn(batch):
        seqs, labels = zip(*batch)
        return torch.stack(seqs), torch.stack(labels)

class LabelSmoothingCrossEntropy(nn.Module):
    def __init__(self, smoothing: float = 0.1):
        super().__init__()
        self.smoothing = smoothing

    def forward(self, logits: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        n_classes = logits.size(-1)
        log_probs = F.log_softmax(logits, dim=-1)

        # Smooth targets
        with torch.no_grad():
            smooth_targets = torch.full_like(log_probs, self.smoothing / (n_classes - 1))
            smooth_targets.scatter_(1, targets.unsqueeze(1), 1.0 - self.smoothing)

        loss = -(smooth_targets * log_probs).sum(dim=-1)
        return loss.mean()


# ══════════════════════════════════════════════════════════════════════════════
# Early Stopping
# ══════════════════════════════════════════════════════════════════════════════

class EarlyStopping:
    def __init__(self, patience: int = 15, min_delta: float = 1e-4):
        self.patience   = patience
        self.min_delta  = min_delta
        self.best_score = None
        self.counter    = 0
        self.should_stop= False

    def __call__(self, score: float) -> bool:
        """score: val F1 (higher = better)"""
        if self.best_score is None:
            self.best_score = score
        elif score < self.best_score + self.min_delta:
            self.counter += 1
            if self.counter >= self.patience:
                self.should_stop = True
        else:
            self.best_score = score
            self.counter    = 0
        return self.should_stop

def compute_metrics(all_preds: List[int], all_labels: List[int],
                    num_classes: int) -> Dict:
    """Tính accuracy, F1 macro, F1 weighted."""
    from collections import defaultdict

    preds  = np.array(all_preds)
    labels = np.array(all_labels)

    accuracy = float((preds == labels).mean())

    # Per-class precision, recall, F1
    tp = defaultdict(int)
    fp = defaultdict(int)
    fn = defaultdict(int)

    for p, l in zip(preds, labels):
        if p == l:
            tp[l] += 1
        else:
            fp[p] += 1
            fn[l] += 1

    f1_per_class    = {}
    support_per_class = {}
    for c in range(num_classes):
        prec = tp[c] / (tp[c] + fp[c]) if (tp[c] + fp[c]) > 0 else 0.0
        rec  = tp[c] / (tp[c] + fn[c]) if (tp[c] + fn[c]) > 0 else 0.0
        f1   = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0
        f1_per_class[c]     = f1
        support_per_class[c]= int((labels == c).sum())

    total_support = sum(support_per_class.values())
    f1_macro      = float(np.mean(list(f1_per_class.values())))
    f1_weighted   = float(sum(
        f1_per_class[c] * support_per_class[c]
        for c in range(num_classes)
    ) / total_support) if total_support > 0 else 0.0

    return {
        'accuracy'   : accuracy,
        'f1_macro'   : f1_macro,
        'f1_weighted': f1_weighted,
    }


# ══════════════════════════════════════════════════════════════════════════════
# Train / Eval loops
# ══════════════════════════════════════════════════════════════════════════════

def train_one_epoch(model, loader, optimizer, criterion, device,
                    grad_clip: float, log_every: int, epoch: int) -> Dict:
    model.train()
    total_loss = 0.0
    all_preds, all_labels = [], []
    t_start = time.time()

    for batch_idx, (seqs, labels) in enumerate(loader):
        seqs   = seqs.to(device, non_blocking=True)     # (B, 120, 201)
        labels = labels.to(device, non_blocking=True)   # (B,)

        optimizer.zero_grad()
        logits, _ = model(seqs)                          # (B, num_classes)
        loss      = criterion(logits, labels)
        loss.backward()

        if grad_clip > 0:
            nn.utils.clip_grad_norm_(model.parameters(), grad_clip)

        optimizer.step()

        total_loss += loss.item()
        preds = logits.argmax(dim=-1).cpu().tolist()
        all_preds.extend(preds)
        all_labels.extend(labels.cpu().tolist())

        if (batch_idx + 1) % log_every == 0:
            avg_loss = total_loss / (batch_idx + 1)
            acc      = sum(p == l for p, l in zip(all_preds, all_labels)) / len(all_preds)
            elapsed  = time.time() - t_start
            logger.info(f"  Epoch {epoch} | Batch {batch_idx+1}/{len(loader)} "
                        f"| Loss {avg_loss:.4f} | Acc {acc:.4f} | {elapsed:.1f}s")

    avg_loss = total_loss / len(loader)
    num_classes = logits.size(-1)
    metrics  = compute_metrics(all_preds, all_labels, num_classes)
    metrics['loss'] = avg_loss
    return metrics


@torch.no_grad()
def evaluate(model, loader, criterion, device, num_classes: int) -> Dict:
    model.eval()
    total_loss = 0.0
    all_preds, all_labels = [], []

    for seqs, labels in loader:
        seqs   = seqs.to(device, non_blocking=True)
        labels = labels.to(device, non_blocking=True)

        logits, _ = model(seqs)
        loss      = criterion(logits, labels)

        total_loss += loss.item()
        all_preds.extend(logits.argmax(dim=-1).cpu().tolist())
        all_labels.extend(labels.cpu().tolist())

    metrics = compute_metrics(all_preds, all_labels, num_classes)
    metrics['loss'] = total_loss / len(loader)
    return metrics


# ══════════════════════════════════════════════════════════════════════════════
# Main trainer
# ══════════════════════════════════════════════════════════════════════════════

def train(cfg: TrainConfig):
    # ── Seed ──────────────────────────────────────────────────────────────────
    torch.manual_seed(cfg.seed)
    np.random.seed(cfg.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(cfg.seed)

    # ── Device ────────────────────────────────────────────────────────────────
    device    = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    n_gpus    = torch.cuda.device_count()
    logger.info(f"Device: {device} | GPUs: {n_gpus}")

    # ── Load data từ RegionalDataset ──────────────────────────────────────────
    from app.pipelines.data_processer import RegionalDataset

    logger.info(f"\n{'='*60}")
    logger.info(f"Training model: {cfg.region.upper()}")
    logger.info(f"Data path     : {cfg.data_path}")
    logger.info(f"{'='*60}")

    ds_helper = RegionalDataset(cfg.data_path, region=cfg.region)

    num_classes = ds_helper.num_classes
    bg_class_id = ds_helper.background_class_id
    label_map   = ds_helper.label_map

    logger.info(f"Region        : {cfg.region}")
    logger.info(f"Num classes   : {num_classes}")
    logger.info(f"Background id : {bg_class_id}")

    train_samples = ds_helper.load_split('train')
    val_samples   = ds_helper.load_split('val')
    test_samples  = ds_helper.load_split('test')

    logger.info(f"Train samples : {len(train_samples)}")
    logger.info(f"Val samples   : {len(val_samples)}")
    logger.info(f"Test samples  : {len(test_samples)}")

    # ── Datasets & Loaders ────────────────────────────────────────────────────
    train_dataset = VSLDataset(train_samples, cfg.data_path, bg_class_id, label_map=label_map, augment=False)
    val_dataset   = VSLDataset(val_samples,   cfg.data_path, bg_class_id, label_map=label_map, augment=False)
    test_dataset  = VSLDataset(test_samples,  cfg.data_path, bg_class_id, label_map=label_map, augment=False)

    train_loader = DataLoader(
        train_dataset,
        batch_size  = cfg.batch_size,
        shuffle     = True,
        num_workers = cfg.num_workers,
        pin_memory  = cfg.pin_memory,
        collate_fn  = VSLDataset.collate_fn,
        drop_last   = True,
    )
    val_loader = DataLoader(
        val_dataset,
        batch_size  = cfg.batch_size * 2,
        shuffle     = False,
        num_workers = cfg.num_workers,
        pin_memory  = cfg.pin_memory,
        collate_fn  = VSLDataset.collate_fn,
    )
    test_loader = DataLoader(
        test_dataset,
        batch_size  = cfg.batch_size * 2,
        shuffle     = False,
        num_workers = cfg.num_workers,
        pin_memory  = cfg.pin_memory,
        collate_fn  = VSLDataset.collate_fn,
    )

    # ── Model ─────────────────────────────────────────────────────────────────
    model = VSLBiLSTM(
        input_dim     = cfg.input_dim,
        hidden_dim    = cfg.hidden_dim,
        num_layers    = cfg.num_layers,
        num_classes   = num_classes,
        dropout       = cfg.dropout,
        attention_dim = cfg.attention_dim,
    )

    # Multi-GPU (Kaggle T4 x2)
    if n_gpus > 1:
        logger.info(f"Using DataParallel on {n_gpus} GPUs")
        model = nn.DataParallel(model)

    model = model.to(device)
    n_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    logger.info(f"Parameters    : {n_params:,}")

    # ── Optimizer & Scheduler ─────────────────────────────────────────────────
    optimizer = AdamW(
        model.parameters(),
        lr           = cfg.learning_rate,
        weight_decay = cfg.weight_decay,
    )
    scheduler = CosineAnnealingLR(
        optimizer,
        T_max   = cfg.num_epochs,
        eta_min = cfg.eta_min,
    )
    criterion    = LabelSmoothingCrossEntropy(smoothing=cfg.label_smoothing)
    early_stop   = EarlyStopping(patience=cfg.patience, min_delta=cfg.min_delta)

    # ── Output paths ──────────────────────────────────────────────────────────
    output_dir = Path(cfg.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path  = output_dir / f'vsl_bilstm_{cfg.region}_best.pth'
    log_path   = output_dir / f'train_log_{cfg.region}.json'

    # ── Training loop ─────────────────────────────────────────────────────────
    best_val_f1  = 0.0
    best_epoch   = 0
    train_history= []

    logger.info(f"\n🚀 Starting training ({cfg.num_epochs} epochs)...")
    logger.info(f"   Checkpoint: {ckpt_path}")
    t_train_start = time.time()

    for epoch in range(1, cfg.num_epochs + 1):
        t_epoch = time.time()

        # Train
        train_metrics = train_one_epoch(
            model, train_loader, optimizer, criterion,
            device, cfg.grad_clip, cfg.log_every, epoch
        )

        # Validate
        val_metrics = evaluate(model, val_loader, criterion, device, num_classes)

        # Scheduler step
        scheduler.step()
        current_lr = scheduler.get_last_lr()[0]

        epoch_time = time.time() - t_epoch
        logger.info(
            f"Epoch {epoch:3d}/{cfg.num_epochs} | "
            f"Train Loss {train_metrics['loss']:.4f} Acc {train_metrics['accuracy']:.4f} | "
            f"Val Loss {val_metrics['loss']:.4f} F1 {val_metrics['f1_macro']:.4f} "
            f"Acc {val_metrics['accuracy']:.4f} | "
            f"LR {current_lr:.2e} | {epoch_time:.1f}s"
        )

        # Save best checkpoint
        val_f1 = val_metrics['f1_macro']
        if val_f1 > best_val_f1 + cfg.min_delta or best_epoch == 0:
            best_val_f1 = val_f1
            best_epoch  = epoch

            # Lưu state dict (unwrap DataParallel nếu cần)
            model_state = (model.module.state_dict()
                           if isinstance(model, nn.DataParallel)
                           else model.state_dict())

            torch.save({
                'epoch'       : epoch,
                'model_state' : model_state,
                'optimizer_state': optimizer.state_dict(),
                'val_f1'      : val_f1,
                'val_accuracy': val_metrics['accuracy'],
                'region'      : cfg.region,
                'label_map'   : label_map,
                'background_class_id': bg_class_id,
                'config': {
                    'input_dim'    : cfg.input_dim,
                    'hidden_dim'   : cfg.hidden_dim,
                    'num_layers'   : cfg.num_layers,
                    'num_classes'  : num_classes,
                    'dropout'      : cfg.dropout,
                    'attention_dim': cfg.attention_dim,
                },
            }, ckpt_path)
            logger.info(f"  ✅ Saved best checkpoint (epoch {epoch}, val_f1={val_f1:.4f})")

        # History
        train_history.append({
            'epoch'       : epoch,
            'train_loss'  : train_metrics['loss'],
            'train_acc'   : train_metrics['accuracy'],
            'val_loss'    : val_metrics['loss'],
            'val_acc'     : val_metrics['accuracy'],
            'val_f1_macro': val_metrics['f1_macro'],
            'val_f1_weighted': val_metrics['f1_weighted'],
            'lr'          : current_lr,
        })

        # Early stopping
        if early_stop(val_f1):
            logger.info(f"⏹️  Early stopping tại epoch {epoch} "
                        f"(best epoch {best_epoch}, val_f1={best_val_f1:.4f})")
            break

    total_time = time.time() - t_train_start
    logger.info(f"\n{'='*60}")
    logger.info(f"Training complete: {total_time/60:.1f} phút")
    logger.info(f"Best epoch: {best_epoch} | Best val F1: {best_val_f1:.4f}")

    # ── Test set evaluation ────────────────────────────────────────────────────
    logger.info(f"\n🔍 Evaluating on TEST SET...")
    ckpt = torch.load(ckpt_path, map_location=device)

    # Load lại model clean (không DataParallel)
    test_model = VSLBiLSTM(
        input_dim     = cfg.input_dim,
        hidden_dim    = cfg.hidden_dim,
        num_layers    = cfg.num_layers,
        num_classes   = num_classes,
        dropout       = cfg.dropout,
        attention_dim = cfg.attention_dim,
    ).to(device)
    test_model.load_state_dict(ckpt['model_state'])
    test_model.eval()

    test_metrics = evaluate(test_model, test_loader, criterion, device, num_classes)

    logger.info(f"TEST RESULTS ({cfg.region.upper()}):")
    logger.info(f"  Accuracy    : {test_metrics['accuracy']:.4f} "
                f"({test_metrics['accuracy']*100:.2f}%)")
    logger.info(f"  F1 Macro    : {test_metrics['f1_macro']:.4f}")
    logger.info(f"  F1 Weighted : {test_metrics['f1_weighted']:.4f}")

    # ── Lưu training log ──────────────────────────────────────────────────────
    log_data = {
        'region'       : cfg.region,
        'best_epoch'   : best_epoch,
        'best_val_f1'  : best_val_f1,
        'test_metrics' : test_metrics,
        'num_classes'  : num_classes,
        'total_train_samples': len(train_dataset),
        'total_val_samples'  : len(val_dataset),
        'total_test_samples' : len(test_dataset),
        'training_time_min'  : total_time / 60,
        'config': {
            'batch_size'     : cfg.batch_size,
            'num_epochs'     : cfg.num_epochs,
            'learning_rate'  : cfg.learning_rate,
            'label_smoothing': cfg.label_smoothing,
            'hidden_dim'     : cfg.hidden_dim,
            'num_layers'     : cfg.num_layers,
        },
        'history': train_history,
    }
    with open(log_path, 'w', encoding='utf-8') as f:
        json.dump(log_data, f, ensure_ascii=False, indent=2)
    logger.info(f"📊 Training log saved: {log_path}")

    return test_metrics


# ══════════════════════════════════════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='VSL Regional Model Trainer v3')

    parser.add_argument('--region',     type=str, required=True,
                        choices=['bac', 'nam', 'trung'],
                        help='Vùng miền cần train: bac | nam | trung')
    parser.add_argument('--data_path',  type=str,
                        default='data/Dataset_Processed_v3',
                        help='Path tới Dataset_Processed_v3')
    parser.add_argument('--output_dir', type=str,
                        default='app/models',
                        help='Thư mục lưu checkpoint')

    # Model hyperparams (thường không cần đổi)
    parser.add_argument('--hidden_dim',   type=int,   default=256)
    parser.add_argument('--num_layers',   type=int,   default=3)
    parser.add_argument('--dropout',      type=float, default=0.3)
    parser.add_argument('--attention_dim',type=int,   default=128)

    # Training hyperparams
    parser.add_argument('--batch_size',      type=int,   default=64)
    parser.add_argument('--num_epochs',      type=int,   default=80)
    parser.add_argument('--learning_rate',   type=float, default=3e-4)
    parser.add_argument('--weight_decay',    type=float, default=1e-4)
    parser.add_argument('--label_smoothing', type=float, default=0.1)
    parser.add_argument('--grad_clip',       type=float, default=1.0)
    parser.add_argument('--patience',        type=int,   default=15)
    parser.add_argument('--num_workers',     type=int,   default=2)
    parser.add_argument('--seed',            type=int,   default=42)

    args = parser.parse_args()

    cfg = TrainConfig(
        region          = args.region,
        data_path       = args.data_path,
        output_dir      = args.output_dir,
        hidden_dim      = args.hidden_dim,
        num_layers      = args.num_layers,
        dropout         = args.dropout,
        attention_dim   = args.attention_dim,
        batch_size      = args.batch_size,
        num_epochs      = args.num_epochs,
        learning_rate   = args.learning_rate,
        weight_decay    = args.weight_decay,
        label_smoothing = args.label_smoothing,
        grad_clip       = args.grad_clip,
        patience        = args.patience,
        num_workers     = args.num_workers,
        seed            = args.seed,
    )

    logger.info("=" * 60)
    logger.info("VSL Regional Model Trainer v3")
    logger.info("=" * 60)
    logger.info(f"Region     : {cfg.region.upper()}")
    logger.info(f"Data path  : {cfg.data_path}")
    logger.info(f"Output dir : {cfg.output_dir}")
    logger.info(f"Epochs     : {cfg.num_epochs}")
    logger.info(f"Batch size : {cfg.batch_size}")
    logger.info(f"LR         : {cfg.learning_rate}")
    logger.info("=" * 60)

    train(cfg)