import os
import logging
from huggingface_hub import login, HfApi

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

DATASET_ROOT = "/home/lakeserl/Documents/Github/Graduation-Thesis/server/data/Dataset"
VIDEOS_DIR = os.path.join(DATASET_ROOT, "Videos")
TEXT_DIR = os.path.join(DATASET_ROOT, "Text")
CSV_PATH = os.path.join(TEXT_DIR, "label.csv")

HF_REPO_ID = "Lakeserl/SignConnect"

def create_readme():
    readme_path = os.path.join(DATASET_ROOT, "README.md")
    video_count = len([f for f in os.listdir(VIDEOS_DIR) if f.endswith('.mp4')])
    label_count = 0
    if os.path.exists(CSV_PATH):
        with open(CSV_PATH, 'r', encoding='utf-8') as f:
            label_count = sum(1 for _ in f) - 1

    with open(readme_path, 'w', encoding='utf-8') as f:
        f.write(f"""---
license: mit
task_categories:
- video-classification
language:
- vi
tags:
- sign-language
- vietnamese
- video
pretty_name: SignConnect - Vietnamese Sign Language Dataset
---

# SignConnect - Vietnamese Sign Language Dataset

Vietnamese Sign Language video dataset from QIPEDC.

- **Videos:** {video_count}
- **Labels:** {label_count}
- **Language:** Vietnamese
- **Source:** [QIPEDC](https://qipedc.moet.gov.vn)

## Usage
```python
from datasets import load_dataset
dataset = load_dataset("Lakeserl/SignConnect")
```
""")
    logger.info(f"✓ Created README")
    return video_count, label_count

logger.info("=" * 60)
logger.info("SignConnect Upload to HuggingFace")
logger.info("=" * 60)

video_count, label_count = create_readme()
logger.info(f"📊 Found: {video_count} videos, {label_count} labels")
logger.info(f"📁 Location: {DATASET_ROOT}")

response = input(f"\nUpload {video_count} videos to {HF_REPO_ID}? (yes/no): ")
if response.lower() in ['yes', 'y']:
    logger.info("🔐 Logging in...")
    login()
    api = HfApi()
    logger.info("📤 Uploading large folder (this will take time)...")
    api.upload_large_folder(
        folder_path=DATASET_ROOT,
        repo_id=HF_REPO_ID,
        repo_type="dataset",
    )

    logger.info("=" * 60)
    logger.info(f"✅ SUCCESS! https://huggingface.co/datasets/{HF_REPO_ID}")
    logger.info("=" * 60)
else:
    logger.info("❌ Cancelled")