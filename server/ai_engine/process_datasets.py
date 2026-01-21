import csv
import logging
import os
import re
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class VSLDatasetsProcessor:
    def __init__(self, base_dir):
        self.base_dir = Path(base_dir)
        self.videos_dir = self.base_dir / "Dataset" / "Videos"
        self.text_dir = self.base_dir / "Dataset" / "Text"
        self.output_dir = self.base_dir / "Processed_Dataset"

        self.region_map = {
            'B': 'mien_bac',
            'N': 'mien_nam',
            'T': 'mien_trung',
            'All': 'all'
        }

    def parse_filename(self, filename):
        name = filename.replace(".mp4", '')

        match = re.match(r'^([A-Z]\d+)([BTN])$', name)
        if match:
            video_id, region = match.groups()
            return {
                'video_id': video_id,
                'region': region,
                'region_name': self.region_map[region],
                'filename': filename
            }

        match = re.match(r'^([A-Z]\d+)$', name)
        if match:
            video_id = match.groups(1)
            return {
                'video_id': video_id,
                'region': 'ALL',
                'region_name': 'all',
                'filename': filename
            }

        return None

    def extract_metadata_from_csv(self):
        csv_path = self.text_dir / "label.csv"

        if not csv_path.exists():
            logger.info(f"File {csv_path} not exists")
            return None

        metadata = []

        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                filename = row['VIDEO']
                label = row['LABEL']

                parsed = self.parse_filename(filename)
                if not parsed:
                    logger.warning(f"Can't parse {filename}")
                    continue

                metadata.append({
                    'original_id': row['ID'],
                    'video_id': parsed['id'],
                    'filename': filename,
                    'label': label,
                    'region': parsed['region'],
                    'region_name': parsed['region_name'],
                    'file_path': str(self.videos_dir / filename),
                })

        logger.info(f"Extracted {len(metadata)} metadata")
        return metadata


