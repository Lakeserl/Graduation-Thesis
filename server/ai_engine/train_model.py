import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import Dataset, DataLoader, Sampler
import numpy as np
import os
import random
from tqdm import tqdm
from sklearn.model_selection import train_test_split
from collections import defaultdict, Counter

class SignLanguageDataset(Dataset):
    def __init__(self, data_dir='data/Dataset_Processed', split='train', train_ratio=0.8, seed=42):
        self.data_dir = data_dir
        self.samples = []
        self.labels = []

        if not os.path.exists(data_dir):
            raise ValueError(f"Data directory not found: {data_dir}")

        all_samples = []
        all_labels = []

        try:
            class_ids = sorted([d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d))],
                               key=lambda x: int(x))
        except ValueError:
            class_ids = sorted([d for d in os.listdir(data_dir) if os.path.isdir(os.path.join(data_dir, d))])

        print(f"🔍 [Init] Scanning {data_dir}...")

        for class_id_str in class_ids:
            class_path = os.path.join(data_dir, class_id_str)
            files = [f for f in os.listdir(class_path) if f.endswith(('.npy', '.npz'))]

            for file_name in files:
                file_path = os.path.join(class_path, file_name)
                all_samples.append(file_path)
                all_labels.append(int(class_id_str))

        if len(all_samples) == 0:
            raise ValueError("No data found!")

        train_samples, val_samples, train_labels, val_labels = train_test_split(
            all_samples, all_labels,
            train_size=train_ratio,
            random_state=seed,
            stratify=all_labels
        )

        if split == 'train':
            self.samples = train_samples
            self.labels = train_labels
        else:
            self.samples = val_samples
            self.labels = val_labels

        print(f"✅ [{split.upper()}] Ready: {len(self.samples)} samples, {len(set(self.labels))} classes")

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        file_path = self.samples[idx]
        try:
            if file_path.endswith('.npz'):
                data = np.load(file_path)
                landmarks = data['sequence']
            else:
                landmarks = np.load(file_path)

            return torch.FloatTensor(landmarks), self.labels[idx]
        except Exception as e:
            print(f"Error loading {file_path}: {e}")
            return torch.zeros((60, 201)), self.labels[idx]

    def get_labels(self):
        return self.labels


# ==========================================
# 2. P-K BATCH SAMPLER
# ==========================================
class PKBatchSampler(Sampler):
    def __init__(self, labels, P=16, K=4):
        self.P = P
        self.K = K
        self.batch_size = P * K
        self.class_to_indices = defaultdict(list)

        for idx, label in enumerate(labels):
            self.class_to_indices[label].append(idx)

        self.classes = list(self.class_to_indices.keys())

        # Check if all classes have enough samples
        min_samples = min(len(indices) for indices in self.class_to_indices.values())
        if min_samples < K:
            print(f"⚠️  Warning: Some classes have < {K} samples. Will use replacement sampling.")

        # Number of batches per epoch
        self.length = max(len(self.classes) // self.P, 1) * 5

        print(f"📊 PKBatchSampler: P={P}, K={K}, Classes={len(self.classes)}, Batches/epoch={self.length}")

    def __iter__(self):
        for _ in range(self.length):
            batch = []
            selected_classes = random.sample(self.classes, min(len(self.classes), self.P))

            for class_id in selected_classes:
                indices = self.class_to_indices[class_id]

                if len(indices) >= self.K:
                    batch.extend(random.sample(indices, self.K))
                else:
                    batch.extend(random.choices(indices, k=self.K))

            random.shuffle(batch)
            yield batch

    def __len__(self):
        return self.length


# ==========================================
# 3. MODEL
# ==========================================
class SignLanguageEncoder(nn.Module):
    def __init__(self, input_dim=201, hidden_dim=256, embedding_dim=128):
        super().__init__()

        self.lstm = nn.LSTM(
            input_dim, hidden_dim,
            num_layers=2,
            batch_first=True,
            bidirectional=True,
            dropout=0.3
        )

        self.attention = nn.MultiheadAttention(
            embed_dim=hidden_dim * 2,
            num_heads=4,
            batch_first=True,
            dropout=0.2
        )

        self.fc = nn.Sequential(
            nn.Linear(hidden_dim * 2, 512),
            nn.BatchNorm1d(512),
            nn.ReLU(),
            nn.Dropout(0.3),
            nn.Linear(512, embedding_dim)
        )

    def forward(self, x):
        # x: (Batch, 60, 201)
        lstm_out, _ = self.lstm(x)

        # Self-Attention
        attn_out, _ = self.attention(lstm_out, lstm_out, lstm_out)

        # Global Pooling
        pooled = attn_out.mean(dim=1)

        # Projection
        embedding = self.fc(pooled)

        # L2 Normalize (CRITICAL for metric learning)
        return F.normalize(embedding, p=2, dim=1)


# ==========================================
# 4. TRIPLET LOSS (FIXED)
# ==========================================
class TripletLoss(nn.Module):
    def __init__(self, margin=0.3):
        super().__init__()
        self.margin = margin

    def forward(self, embeddings, labels):
        """
        Triplet Loss with online hard mining

        Args:
            embeddings: (batch_size, embedding_dim) - L2 normalized
            labels: (batch_size,) - class labels
        """
        # Compute pairwise distance matrix
        dist_matrix = torch.cdist(embeddings, embeddings, p=2)

        batch_size = embeddings.size(0)

        # Create masks for positive and negative pairs
        # labels: (batch_size,) -> (batch_size, 1)
        labels_col = labels.unsqueeze(1)  # (batch, 1)
        labels_row = labels.unsqueeze(0)  # (1, batch)

        # Positive mask: same class, different sample
        mask_pos = (labels_col == labels_row)  # (batch, batch)
        mask_pos.fill_diagonal_(False)  # Exclude self

        # Negative mask: different class
        mask_neg = (labels_col != labels_row)

        # Initialize loss
        loss = 0.0
        num_valid_triplets = 0

        for i in range(batch_size):
            # Get positive and negative distances for anchor i
            pos_dists = dist_matrix[i][mask_pos[i]]
            neg_dists = dist_matrix[i][mask_neg[i]]

            # Skip if no positive or negative samples
            if len(pos_dists) == 0 or len(neg_dists) == 0:
                continue

            # Hard mining: hardest positive (farthest) and hardest negative (closest)
            hardest_pos = pos_dists.max()
            hardest_neg = neg_dists.min()

            # Triplet loss
            triplet_loss = F.relu(hardest_pos - hardest_neg + self.margin)

            if triplet_loss > 0:
                loss += triplet_loss
                num_valid_triplets += 1

        # Return average loss over valid triplets
        if num_valid_triplets == 0:
            return torch.tensor(0.0, device=embeddings.device, requires_grad=True)

        return loss / num_valid_triplets


# ==========================================
# 5. VALIDATION ACCURACY
# ==========================================
def compute_accuracy(model, val_loader, device, k=5):
    """
    Compute Top-K accuracy on validation set
    Uses nearest neighbor classification
    """
    model.eval()

    # Collect all embeddings and labels
    all_embeddings = []
    all_labels = []

    with torch.no_grad():
        for landmarks, labels in val_loader:
            landmarks = landmarks.to(device)
            embeddings = model(landmarks)

            all_embeddings.append(embeddings.cpu())
            all_labels.append(labels)

    all_embeddings = torch.cat(all_embeddings, dim=0)  # (N, embedding_dim)
    all_labels = torch.cat(all_labels, dim=0)  # (N,)

    # Compute distance matrix
    dist_matrix = torch.cdist(all_embeddings, all_embeddings, p=2)

    # For each sample, find k nearest neighbors (excluding itself)
    topk_indices = dist_matrix.topk(k + 1, largest=False, dim=1).indices[:, 1:]  # (N, k)

    # Get labels of k nearest neighbors
    topk_labels = all_labels[topk_indices]  # (N, k)

    # Check if true label is in top-k
    correct = (topk_labels == all_labels.unsqueeze(1)).any(dim=1).sum().item()

    accuracy = correct / len(all_labels) * 100

    return accuracy


# ==========================================
# 6. MAIN TRAINING LOOP
# ==========================================
def main():
    # Configuration
    DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    P = 16  # Classes per batch
    K = 4  # Samples per class
    BATCH_SIZE = P * K
    EPOCHS = 50
    LR = 0.001
    DATA_DIR = 'data/Dataset_Processed'

    print("=" * 60)
    print("SIGN LANGUAGE RECOGNITION - METRIC LEARNING")
    print("=" * 60)
    print(f"🖥️  Device: {DEVICE}")
    print(f"📊 Batch: P={P}, K={K}, Size={BATCH_SIZE}")

    # Load datasets
    try:
        train_ds = SignLanguageDataset(DATA_DIR, split='train')
        val_ds = SignLanguageDataset(DATA_DIR, split='val')
    except Exception as e:
        print(f"❌ Error loading data: {e}")
        return

    # Create data loaders
    train_sampler = PKBatchSampler(train_ds.get_labels(), P=P, K=K)
    train_loader = DataLoader(train_ds, batch_sampler=train_sampler, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=64, shuffle=False, num_workers=0)

    # Initialize model
    model = SignLanguageEncoder(
        input_dim=201,
        hidden_dim=256,
        embedding_dim=128
    ).to(DEVICE)

    criterion = TripletLoss(margin=0.3)
    optimizer = torch.optim.Adam(model.parameters(), lr=LR, weight_decay=1e-5)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode='max', patience=3, factor=0.5
    )

    print(f"\n📊 Model parameters: {sum(p.numel() for p in model.parameters()):,}")

    best_acc = 0.0
    patience_counter = 0
    patience = 7

    # Training loop
    for epoch in range(EPOCHS):
        print(f"\n{'=' * 60}")
        print(f"Epoch {epoch + 1}/{EPOCHS}")
        print(f"{'=' * 60}")

        # --- TRAINING ---
        model.train()
        train_loss = 0
        steps = 0

        pbar = tqdm(train_loader, desc="Training")
        for landmarks, labels in pbar:
            landmarks = landmarks.to(DEVICE)
            labels = labels.to(DEVICE)

            optimizer.zero_grad()
            embeddings = model(landmarks)
            loss = criterion(embeddings, labels)

            if loss.item() > 0:  # Only backprop if there are valid triplets
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()

                train_loss += loss.item()
                steps += 1

            pbar.set_postfix({'loss': f"{loss.item():.4f}"})

        avg_train_loss = train_loss / max(steps, 1)

        # --- VALIDATION ---
        val_acc = compute_accuracy(model, val_loader, DEVICE, k=5)

        current_lr = optimizer.param_groups[0]['lr']
        print(f"Train Loss: {avg_train_loss:.4f} | Val Top-5 Acc: {val_acc:.2f}% | LR: {current_lr:.6f}")

        # Learning rate scheduling
        scheduler.step(val_acc)

        # Save best model
        if val_acc > best_acc:
            best_acc = val_acc
            torch.save({
                'epoch': epoch,
                'model_state_dict': model.state_dict(),
                'optimizer_state_dict': optimizer.state_dict(),
                'train_loss': avg_train_loss,
                'val_acc': val_acc,
            }, 'sign_encoder_best.pth')
            print(f"✅ New Best Model! Accuracy: {val_acc:.2f}%")
            patience_counter = 0
        else:
            patience_counter += 1
            print(f"⏳ Patience: {patience_counter}/{patience}")

        # Early stopping
        if patience_counter >= patience:
            print(f"\n⚠️  Early stopping triggered")
            break

    print(f"\n{'=' * 60}")
    print(f"✅ TRAINING COMPLETED!")
    print(f"📁 Best model: sign_encoder_best.pth")
    print(f"🎯 Best accuracy: {best_acc:.2f}%")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()