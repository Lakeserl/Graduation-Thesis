import os

file_path = 'data/collectors/download_data.py'
with open(file_path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

insert_index = None
for i, line in enumerate(lines):
    if 'def upload_to_huggingface' in line:
        insert_index = i
        break
ur eyes, nose, and mouth)
new_function = '''def create_dataset_card():
    """Create README.md for HuggingFace"""
    readme_path = os.path.join(DATASET_ROOT, "README.md")
    video_count = len([f for f in os.listdir(VIDEOS_DIR) if f.endswith('.mp4')])
    label_count = 0
    if os.path.exists(CSV_PATH):
        with open(CSV_PATH, 'r', encoding='utf-8') as f:
            label_count = sum(1 for _ in f) - 1

    readme_content = f"""---
license: mit
task_categories:
- video-classification
language:
- vi
tags:
- sign-language
pretty_name: SignConnect Dataset
---
# SignConnect - Vietnamese Sign Language Dataset
Total Videos: {video_count} | Labels: {label_count}
Source: https://qipedc.moet.gov.vn
"""
    with open(readme_path, 'w', encoding='utf-8') as f:
        f.write(readme_content)
    logger.info(f"Created README: {readme_path}")

'''

lines.insert(insert_index, new_function)
with open(file_path, 'w', encoding='utf-8') as f:
    f.writelines(lines)
print("✅ Fixed!")