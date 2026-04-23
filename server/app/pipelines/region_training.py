"""
Regional Model Training Pipeline
=================================
Training models cho 3 khu vực: Bắc (North), Trung (Central), Nam (South)
Mỗi region có dataset riêng, training riêng, nhưng architecture giống nhau.

Output: {region}_model.pth trong server/app/models/
"""

import os
import json
import logging
from pathlib import Path
from typing import Dict, List, Tuple
import numpy as np

import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Dataset
from torch.optim import AdamW
from torch.optim.lr_scheduler import CosineAnnealingLR

logger = logging.getLogger(__name__)

# Constants (match kaggle_train.py)
N_UPPER_BODY_POSE = 25
N_HAND_LANDMARKS = 21
N_TOTAL_LANDMARKS = N_UPPER_BODY_POSE + N_HAND_LANDMARKS * 2  # 67
LANDMARKS_DIM = N_TOTAL_LANDMARKS * 3  # 201
TARGET_FRAMES = 120


class RegionalDataset(Dataset):
    """Dataset cho một region cụ thể"""
    def __init__(self, data_dir: str, region: str, split='train'):
        self.region = region
        self.data_dir = Path(data_dir)
        self.split = split
        self.samples = []
        self.vocabulary = {}
        
        # Load data theo region
        region_idx = {'bac': 0, 'trung': 1, 'nam': 2}
        self._load_data(region_idx[region])
    
    def _load_data(self, region_idx: int):
        """Load dữ liệu cho region cụ thể"""
        # Giả sử dữ liệu đã được xử lý thành .npy files
        # data_dir/
        #   ├── bac/
        #   │   ├── processed_X_{train|val}.npy
        #   │   ├── processed_y_{train|val}.npy
        #   │   └── vocab.json
        #   ├── trung/
        #   └── nam/
        
        region_names = ['bac', 'trung', 'nam']
        region_dir = self.data_dir / region_names[region_idx]
        
        if not region_dir.exists():
            logger.warning(f"Region directory not found: {region_dir}")
            return
        
        # Load features and labels
        X_file = region_dir / f"processed_X_{self.split}.npy"
        y_file = region_dir / f"processed_y_{self.split}.npy"
        vocab_file = region_dir / "vocab.json"
        
        if X_file.exists() and y_file.exists():
            self.X = np.load(X_file)
            self.y = np.load(y_file)
            
            # Load vocabulary
            if vocab_file.exists():
                with open(vocab_file) as f:
                    self.vocabulary = json.load(f)
            
            logger.info(f"Loaded {len(self.X)} samples for region {region_names[region_idx]}")
    
    def __len__(self):
        return len(self.X) if hasattr(self, 'X') else 0
    
    def __getitem__(self, idx):
        if not hasattr(self, 'X'):
            raise RuntimeError("Dataset not loaded")
        
        features = torch.FloatTensor(self.X[idx])
        label = torch.LongTensor([self.y[idx]])
        
        return features, label


class RegionalModelTrainer:
    """Train model cho mỗi region"""
    
    def __init__(self, region: str, model_save_dir: str = 'app/models'):
        self.region = region
        self.model_save_dir = Path(model_save_dir)
        self.model_save_dir.mkdir(parents=True, exist_ok=True)
        
        # Model architecture (from inference.py)
        self.model = self._build_model()
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        self.model.to(self.device)
        
        # Training params
        self.lr = 1e-3
        self.epochs = 100
        self.batch_size = 32
        self.optimizer = AdamW(self.model.parameters(), lr=self.lr)
        self.scheduler = CosineAnnealingLR(self.optimizer, T_max=self.epochs)
        self.criterion = nn.CrossEntropyLoss()
        
        logger.info(f"✅ Trainer initialized for region: {region}")
    
    def _build_model(self, num_classes: int = 490):
        """Xây dựng BiLSTM model (from inference.py)"""
        from app.pipelines.inference import VSLBiLSTM
        return VSLBiLSTM(
            input_dim=LANDMARKS_DIM,
            hidden_dim=256,
            num_layers=3,
            num_classes=num_classes,
            dropout=0.3,
            attention_dim=128
        )
    
    def train(self, train_loader, val_loader, save_best_only=True):
        """Train model for one region"""
        best_val_loss = float('inf')
        
        for epoch in range(self.epochs):
            # Train
            train_loss = self._train_epoch(train_loader)
            
            # Validate
            val_loss = self._validate(val_loader)
            
            # Learning rate schedule
            self.scheduler.step()
            
            # Save checkpoint
            if val_loss < best_val_loss:
                best_val_loss = val_loss
                self._save_model(epoch, train_loss, val_loss)
                logger.info(f"[{self.region}] Epoch {epoch+1}: Loss={train_loss:.4f} | Val={val_loss:.4f} ⭐")
            else:
                logger.info(f"[{self.region}] Epoch {epoch+1}: Loss={train_loss:.4f} | Val={val_loss:.4f}")
    
    def _train_epoch(self, train_loader):
        self.model.train()
        total_loss = 0
        
        for features, labels in train_loader:
            features, labels = features.to(self.device), labels.to(self.device)
            
            self.optimizer.zero_grad()
            logits, _ = self.model(features)
            loss = self.criterion(logits, labels.squeeze())
            
            loss.backward()
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), max_norm=1.0)
            self.optimizer.step()
            
            total_loss += loss.item()
        
        return total_loss / len(train_loader)
    
    def _validate(self, val_loader):
        self.model.eval()
        total_loss = 0
        
        with torch.no_grad():
            for features, labels in val_loader:
                features, labels = features.to(self.device), labels.to(self.device)
                logits, _ = self.model(features)
                loss = self.criterion(logits, labels.squeeze())
                total_loss += loss.item()
        
        return total_loss / len(val_loader)
    
    def _save_model(self, epoch, train_loss, val_loss):
        """Save model checkpoint với metadata"""
        checkpoint = {
            'epoch': epoch,
            'model_state_dict': self.model.state_dict(),
            'optimizer_state_dict': self.optimizer.state_dict(),
            'train_loss': train_loss,
            'val_loss': val_loss,
            'region': self.region,
            'architecture': {
                'input_dim': LANDMARKS_DIM,
                'hidden_dim': 256,
                'num_layers': 3,
                'num_classes': 490,
            }
        }
        
        model_path = self.model_save_dir / f"vsl_bilstm_{self.region}_best.pth"
        torch.save(checkpoint, model_path)
        logger.info(f"  Saved to: {model_path}")


def train_regional_models(data_dir: str = 'data/Dataset_Processed'):
    """
    Train models cho tất cả 3 regions
    
    Cách dùng:
        from app.pipelines.region_training import train_regional_models
        train_regional_models('data/Dataset_Processed')
    """
    regions = ['bac', 'trung', 'nam']
    
    for region in regions:
        logger.info(f"\n{'='*60}")
        logger.info(f"Training for region: {region.upper()}")
        logger.info(f"{'='*60}")
        
        # Load dataset
        train_dataset = RegionalDataset(data_dir, region, split='train')
        val_dataset = RegionalDataset(data_dir, region, split='val')
        
        if len(train_dataset) == 0:
            logger.error(f"No training data for region: {region}")
            continue
        
        train_loader = DataLoader(
            train_dataset,
            batch_size=32,
            shuffle=True,
            num_workers=2
        )
        val_loader = DataLoader(
            val_dataset,
            batch_size=32,
            shuffle=False,
            num_workers=2
        )
        
        # Train
        trainer = RegionalModelTrainer(region)
        trainer.train(train_loader, val_loader)
        
        logger.info(f"✅ Region {region.upper()} training completed!")
    
    logger.info(f"\n{'='*60}")
    logger.info("✅ All regional models training completed!")
    logger.info(f"{'='*60}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    train_regional_models()
