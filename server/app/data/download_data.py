from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.wait import WebDriverWait
from selenium.webdriver.common.by import By
from selenium.common.exceptions import TimeoutException, NoSuchElementException
import os
import csv
import requests
import urllib.request
import zipfile
from tqdm import tqdm
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
import time
import json
from pathlib import Path
import logging
from huggingface_hub import login, upload_folder, HfApi
import uuid

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('../crawler.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

BASE_URL = "https://qipedc.moet.gov.vn"
CHROME_DRIVER_URL = "https://storage.googleapis.com/chrome-for-testing-public/131.0.6778.204/linux64/chromedriver-linux64.zip"
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROME_DRIVER_PATH = os.path.join(BASE_DIR, "chromedriver-linux64", "chromedriver")
VIDEOS_DIR = os.path.join(BASE_DIR, "Dataset", "Videos")
TEXT_DIR = os.path.join(BASE_DIR, "Dataset", "Text")
CSV_PATH = os.path.join(TEXT_DIR, "label.csv")
PROGRESS_FILE = os.path.join(TEXT_DIR, "crawl_progress.json")
DATASET_ROOT = os.path.join(BASE_DIR, "Dataset")

HF_REPO_ID = "Lakeserl/SignConnect"
HF_REPO_TYPE = "dataset"

MIN_VIDEO_SIZE = 1024
VIDEO_EXTENSIONS = ['.mp4', '.avi', '.mov', '.webm']

# Thread-safe locks and counters
csv_lock = threading.Lock()
progress_lock = threading.Lock()
id_counter_lock = threading.Lock()
current_id = 0

os.makedirs(VIDEOS_DIR, exist_ok=True)
os.makedirs(TEXT_DIR, exist_ok=True)


class ThreadSafeIDCounter:
    def __init__(self, start_value=0):
        self.value = start_value
        self.lock = threading.Lock()

    def get_next(self):
        with self.lock:
            self.value += 1
            return self.value

    def set_value(self, value):
        with self.lock:
            self.value = value


id_counter = ThreadSafeIDCounter()


def download_chrome_driver():
    if os.path.exists(CHROME_DRIVER_PATH):
        logger.info("ChromeDriver already exists")
        return

    try:
        logger.info("Downloading ChromeDriver...")

        zip_filename = 'chromedriver-linux64.zip'
        urllib.request.urlretrieve(CHROME_DRIVER_URL, zip_filename)
        logger.info("ChromeDriver downloaded")

        # Extract to BASE_DIR
        logger.info(f"Extracting to {BASE_DIR}...")
        with zipfile.ZipFile(zip_filename, 'r') as zip_ref:
            zip_ref.extractall(BASE_DIR)

        # Clean up zip file
        os.remove(zip_filename)

        # Verify extraction
        if not os.path.exists(CHROME_DRIVER_PATH):
            raise FileNotFoundError(f"ChromeDriver not found at expected path: {CHROME_DRIVER_PATH}")

        # Make executable
        os.chmod(CHROME_DRIVER_PATH, 0o755)
        logger.info(f"ChromeDriver downloaded and extracted successfully to: {CHROME_DRIVER_PATH}")

    except Exception as e:
        logger.error(f"Failed to download ChromeDriver: {e}")
        # Clean up any partial files
        if os.path.exists(zip_filename):
            os.remove(zip_filename)
        raise

def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            return json.load(f)
    return {'last_page': 1, 'downloaded_videos': set(), 'failed_videos': []}


def save_progress(progress):
    with progress_lock:
        progress_copy = progress.copy()
        progress_copy['downloaded_videos'] = list(progress_copy['downloaded_videos'])

        with open(PROGRESS_FILE, 'w') as f:
            json.dump(progress_copy, f, indent=2)


def init_csv():
    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH, 'w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow(["ID", "VIDEO", "LABEL"])
        logger.info("Created new CSV file")
        id_counter.set_value(0)
    else:
        with open(CSV_PATH, 'r', encoding='utf-8') as file:
            row_count = sum(1 for _ in file) - 1
            id_counter.set_value(row_count)
            logger.info(f"CSV exists with {row_count} entries. Starting ID from {row_count + 1}")


def get_existing_entries():
    existing = {}
    if not os.path.exists(CSV_PATH):
        return existing

    try:
        with open(CSV_PATH, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                existing[row['VIDEO']] = (row['ID'], row['LABEL'])
    except Exception as e:
        logger.error(f"Error reading CSV: {e}")

    return existing


def add_to_csv(video_id, filename, label):
    with csv_lock:
        existing_entries = get_existing_entries()

        if filename in existing_entries:
            logger.debug(f"Entry {filename} already exists in CSV, skipping")
            return
        unique_id = id_counter.get_next()

        with open(CSV_PATH, 'a', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow([unique_id, filename, label])

        logger.debug(f"Added to CSV: ID={unique_id}, VIDEO={filename}")


def verify_video_url(url, timeout=5):
    try:
        response = requests.head(url, timeout=timeout, allow_redirects=True, verify=False)

        if response.status_code == 200:
            content_length = int(response.headers.get('content-length', 0))
            return True, content_length
        elif response.status_code == 404:
            logger.warning(f"Video not found (404): {url}")
            return False, 0
        else:
            logger.warning(f"Unexpected status {response.status_code}: {url}")
            return False, 0

    except requests.exceptions.Timeout:
        logger.warning(f"Timeout verifying URL: {url}")
        return False, 0
    except Exception as e:
        logger.warning(f"Error verifying URL {url}: {e}")
        return False, 0


def validate_video_file(filepath):
    if not os.path.exists(filepath):
        return False, "File does not exist"

    file_size = os.path.getsize(filepath)
    if file_size < MIN_VIDEO_SIZE:
        return False, f"File too small ({file_size} bytes)"

    file_ext = os.path.splitext(filepath)[1].lower()
    if file_ext not in VIDEO_EXTENSIONS:
        return False, f"Invalid extension: {file_ext}"

    try:
        with open(filepath, 'rb') as f:
            f.read(1024)
        return True, "Valid"
    except Exception as e:
        return False, f"Cannot read file: {e}"


def scrape_page(driver, page_num):
    videos = []

    try:
        logger.info(f"Scraping page {page_num}...")
        
        # Wait longer and look for the video grid container
        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.TAG_NAME, "section"))
        )
        
        # Additional wait for dynamic content
        time.sleep(2)

        # Find all img elements with thumbs in src - these are the video thumbnails
        thumbnail_images = driver.find_elements(By.CSS_SELECTOR, "img[src*='thumbs']")
        logger.info(f"Found {len(thumbnail_images)} thumbnail images")
        
        if not thumbnail_images:
            logger.warning(f"No video thumbnails found on page {page_num}")
            driver.save_screenshot(f"page_{page_num}_no_videos.png")
            return videos

        # Process each thumbnail
        for idx, img_elem in enumerate(thumbnail_images, 1):
            try:
                # Get thumbnail URL
                thumbs_url = img_elem.get_attribute("src")
                if not thumbs_url or 'thumbs' not in thumbs_url:
                    logger.warning(f"Invalid thumbnail URL for image {idx}")
                    continue

                # Extract video ID from thumbnail URL
                video_id = thumbs_url.replace("https://qipedc.moet.gov.vn/thumbs/", "").replace(".png", "")
                video_url = f"{BASE_URL}/videos/{video_id}.mp4"

                # Find the parent link element that contains this image
                try:
                    parent_link = img_elem.find_element(By.XPATH, "./ancestor::a[1]")
                except Exception:
                    logger.warning(f"Could not find parent link for image {idx}")
                    continue

                # Try multiple approaches to get the label text
                label = None
                
                # Method 1: Look for <p> tag as sibling or child of parent
                try:
                    label_elem = parent_link.find_element(By.CSS_SELECTOR, "p")
                    label = label_elem.text.strip()
                except Exception:
                    pass
                
                # Method 2: Get all text from the parent link
                if not label:
                    try:
                        parent_text = parent_link.text.strip()
                        if parent_text:
                            label = parent_text
                    except Exception:
                        pass
                
                # Method 3: Look in the parent container (div/section)
                if not label:
                    try:
                        container = parent_link.find_element(By.XPATH, "./parent::*")
                        # Try to find a text element
                        text_elems = container.find_elements(By.XPATH, ".//*[text()]")
                        for te in text_elems:
                            text = te.text.strip()
                            if text and len(text) > 0 and len(text) < 100:  # Reasonable label length
                                label = text
                                break
                    except Exception:
                        pass
                
                # Method 4: Look for any text near the image
                if not label:
                    try:
                        # Go up to grandparent and get all text
                        grandparent = parent_link.find_element(By.XPATH, "./parent::*/parent::*")
                        all_text = grandparent.text.strip()
                        # Take first line if multiple lines
                        if all_text:
                            label = all_text.split('\n')[0].strip()
                    except Exception:
                        pass

                if not label or len(label) == 0:
                    logger.warning(f"Empty label for video {idx} (ID: {video_id}) on page {page_num}")
                    # Log the HTML for debugging
                    try:
                        logger.debug(f"Parent HTML: {parent_link.get_attribute('outerHTML')[:200]}")
                    except Exception:
                        pass
                    continue

                videos.append({
                    'video_id': video_id,
                    'label': label,
                    'video_url': video_url,
                    'page': page_num
                })
                
                logger.debug(f"Extracted video {idx}: {video_id} - {label}")

            except Exception as e:
                logger.warning(f"Error extracting video {idx} on page {page_num}: {e}")
                continue

        logger.info(f"Successfully scraped {len(videos)} videos from page {page_num}")
        
        if len(videos) == 0 and len(thumbnail_images) > 0:
            # We found images but no labels - save HTML for debugging
            try:
                with open(f'page_{page_num}_source.html', 'w', encoding='utf-8') as f:
                    f.write(driver.page_source)
                logger.warning(f"Saved page source to page_{page_num}_source.html for debugging")
            except OSError as io_err:
                logger.debug(f"Failed to save debug HTML for page {page_num}: {io_err}")
        
        return videos

    except TimeoutException:
        logger.error(f"Timeout waiting for page {page_num} to load")
        driver.save_screenshot(f"page_{page_num}_timeout.png")
        return videos
    except Exception as e:
        logger.error(f"Error scraping page {page_num}: {e}")
        driver.save_screenshot(f"page_{page_num}_error.png")
        import traceback
        logger.error(traceback.format_exc())
        return videos


def navigate_to_page(driver, target_page):
    try:
        # Wait for pagination buttons to load
        time.sleep(2)
        
        buttons = driver.find_elements(By.CSS_SELECTOR, "button")
        
        logger.info(f"Found {len(buttons)} buttons on the page")

        # Try to find the specific page button
        for btn in buttons:
            try:
                btn_text = btn.text.strip()
                if btn_text == str(target_page):
                    logger.info(f"Clicking page button: {target_page}")
                    driver.execute_script("arguments[0].scrollIntoView(true);", btn)
                    time.sleep(0.5)
                    btn.click()
                    time.sleep(3)  # Wait for page to load
                    logger.info(f"Navigated to page {target_page}")
                    return True
            except Exception as e:
                logger.debug(f"Error clicking page button {btn_text}: {e}")
                continue

        # If direct page button not found, try "Next" button
        for btn in buttons:
            try:
                aria_label = btn.get_attribute("aria-label")
                btn_text = btn.text.strip()
                
                if (aria_label and "next" in aria_label.lower()) or ">" in btn_text or "next" in btn_text.lower():
                    logger.info("Clicking 'Next' button")
                    driver.execute_script("arguments[0].scrollIntoView(true);", btn)
                    time.sleep(0.5)
                    btn.click()
                    time.sleep(3)  # Wait for page to load
                    logger.info(f"Clicked 'Next' button")
                    return True
            except Exception as e:
                logger.debug(f"Error clicking next button: {e}")
                continue

        logger.warning(f"Could not navigate to page {target_page}")
        driver.save_screenshot(f"navigation_failed_page_{target_page}.png")
        return False

    except Exception as e:
        logger.error(f"Error navigating to page {target_page}: {e}")
        return False

def crawl_videos(start_page=1, max_pages=220):
    logger.info("=" * 60)
    logger.info("STARTING VIDEO CRAWLER")
    logger.info("=" * 60)

    options = Options()
    options.add_argument('--headless')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-gpu')
    options.add_argument('--window-size=1920,1080')
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_argument('--ignore-certificate-errors')
    options.add_argument('--allow-insecure-localhost')

    driver = webdriver.Chrome(options=options)

    all_videos = []

    try:
        driver.get(f"{BASE_URL}/dictionary")
        logger.info("Connected to QIPEDC dictionary")
        time.sleep(5)  # Increased wait time for initial page load

        # Scrape first page (page 1)
        current_page = 1
        consecutive_failures = 0

        while current_page <= max_pages:
            videos = scrape_page(driver, current_page)

            if videos:
                all_videos.extend(videos)
                consecutive_failures = 0
                logger.info(f"Total videos collected so far: {len(all_videos)}")
            else:
                consecutive_failures += 1
                logger.warning(f"Failed to scrape page {current_page} ({consecutive_failures} consecutive failures)")

                if consecutive_failures >= 5:
                    logger.error("Too many consecutive failures. Stopping crawler.")
                    break

            # Navigate to next page
            if current_page < max_pages:
                success = navigate_to_page(driver, current_page + 1)
                if not success:
                    logger.warning("Could not navigate to next page. Stopping.")
                    break

            current_page += 1
            time.sleep(2)  # Wait between pages

        logger.info(f"Crawling completed. Found {len(all_videos)} videos total")

    except Exception as e:
        logger.error(f"Critical error during crawling: {e}")
        driver.save_screenshot("error_screenshot.png")
        import traceback
        logger.error(traceback.format_exc())

    finally:
        driver.quit()

    return all_videos


def download_video(video_data, progress, existing_entries):
    video_id = video_data['video_id']
    video_url = video_data['video_url']
    label = video_data['label']
    filename = f"{video_id}.mp4"
    output_path = os.path.join(VIDEOS_DIR, filename)

    if filename in existing_entries:
        logger.debug(f"Skipping {filename} (already in CSV)")
        return True, video_id, filename, "Already in CSV"

    if filename in progress['downloaded_videos']:
        logger.debug(f"Skipping {filename} (already downloaded this session)")
        return True, video_id, filename, "Already downloaded"

    if os.path.exists(output_path):
        is_valid, msg = validate_video_file(output_path)
        if is_valid:
            logger.info(f"Skipping {filename} (valid file exists)")
            add_to_csv(video_id, filename, label)
            progress['downloaded_videos'].add(filename)
            return True, video_id, filename, "File exists and valid"
        else:
            logger.warning(f"Existing file invalid ({msg}), re-downloading: {filename}")
            os.remove(output_path)

    try:
        logger.info(f"Verifying URL for: {filename}")
        url_exists, expected_size = verify_video_url(video_url)

        if not url_exists:
            error_msg = "URL not accessible"
            logger.error(f"✗ {filename}: {error_msg}")
            progress['failed_videos'].append({
                'video_id': video_id,
                'filename': filename,
                'error': error_msg
            })
            return False, video_id, filename, error_msg

        logger.info(f"Downloading: {filename} (expected: {expected_size} bytes)")
        response = requests.get(video_url, stream=True, timeout=60, verify=False)
        response.raise_for_status()

        total_size = int(response.headers.get('content-length', 0))

        with open(output_path, 'wb') as file:
            if total_size > 0:
                with tqdm(total=total_size, unit='B', unit_scale=True,
                          desc=filename, leave=False) as pbar:
                    for chunk in response.iter_content(chunk_size=8192):
                        size = file.write(chunk)
                        pbar.update(size)
            else:
                file.write(response.content)

        is_valid, validation_msg = validate_video_file(output_path)

        if not is_valid:
            error_msg = f"Validation failed: {validation_msg}"
            logger.error(f"✗ {filename}: {error_msg}")
            os.remove(output_path)
            progress['failed_videos'].append({
                'video_id': video_id,
                'filename': filename,
                'error': error_msg
            })
            return False, video_id, filename, error_msg

        add_to_csv(video_id, filename, label)

        progress['downloaded_videos'].add(filename)

        logger.info(f"✓ Downloaded and validated: {filename}")
        return True, video_id, filename, "Success"

    except requests.exceptions.Timeout:
        error_msg = "Download timeout"
        logger.error(f"✗ {filename}: {error_msg}")
    except requests.exceptions.RequestException as e:
        error_msg = f"Request error: {str(e)}"
        logger.error(f"✗ {filename}: {error_msg}")
    except Exception as e:
        error_msg = f"Unexpected error: {str(e)}"
        logger.error(f"✗ {filename}: {error_msg}")

    if os.path.exists(output_path):
        os.remove(output_path)

    progress['failed_videos'].append({
        'video_id': video_id,
        'filename': filename,
        'error': error_msg
    })

    return False, video_id, filename, error_msg


def download_all_videos(videos, max_workers=3):
    logger.info("=" * 60)
    logger.info(f"STARTING DOWNLOAD: {len(videos)} videos")
    logger.info("=" * 60)

    init_csv()

    existing_entries = get_existing_entries()
    logger.info(f"Found {len(existing_entries)} existing entries in CSV")

    progress = load_progress()
    progress['downloaded_videos'] = set(progress.get('downloaded_videos', []))

    remaining_videos = [
        v for v in videos
        if f"{v['video_id']}.mp4" not in existing_entries
           and f"{v['video_id']}.mp4" not in progress['downloaded_videos']
    ]

    if remaining_videos:
        logger.info(f"Remaining videos to download: {len(remaining_videos)}")
    else:
        logger.info("All videos already downloaded!")
        return

    success_count = 0
    fail_count = 0
    skip_count = 0

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_video = {
            executor.submit(download_video, video, progress, existing_entries): video
            for video in remaining_videos
        }

        with tqdm(total=len(remaining_videos), desc="Overall Progress") as pbar:
            for future in as_completed(future_to_video):
                success, video_id, filename, msg = future.result()

                if success:
                    if "Already" in msg or "exists" in msg:
                        skip_count += 1
                    else:
                        success_count += 1
                else:
                    fail_count += 1

                pbar.update(1)
                pbar.set_postfix({
                    'success': success_count,
                    'skipped': skip_count,
                    'failed': fail_count
                })

                if (success_count + fail_count + skip_count) % 10 == 0:
                    save_progress(progress)

    save_progress(progress)

    # Summary
    logger.info("=" * 60)
    logger.info("DOWNLOAD COMPLETED")
    logger.info(f"  Success: {success_count}")
    logger.info(f"  Skipped: {skip_count}")
    logger.info(f"  Failed: {fail_count}")
    logger.info(f"  Total: {success_count + skip_count + fail_count}")
    logger.info(f"  Videos directory: {VIDEOS_DIR}")
    logger.info(f"  Labels file: {CSV_PATH}")

    if fail_count > 0:
        logger.warning(f"\n⚠ {fail_count} videos failed. Check 'failed_videos' in {PROGRESS_FILE}")

    logger.info("=" * 60)

def create_dataset_card():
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
- sign-language-recognition
language:
- vi
size_categories:
- 1K<n<10K
tags:
- sign-language
- vietnamese
- video
- accessibility
pretty_name: SignConnect - Vietnamese Sign Language Dataset
---

# SignConnect - Vietnamese Sign Language Dataset

## Dataset Description

This dataset contains Vietnamese sign language videos collected from the QIPEDC (Từ điển Ngôn ngữ Ký hiệu Việt Nam) platform.

### Dataset Summary

- **Total Videos:** {video_count}
- **Total Labels:** {label_count}
- **Language:** Vietnamese (vi)
- **Format:** MP4 videos
- **Source:** [QIPEDC](https://qipedc.moet.gov.vn)

### Supported Tasks

- Sign language recognition
- Video classification
- Gesture recognition
- Accessibility research

## Dataset Structure

```
Dataset/
├── Videos/           # Video files (.mp4)
└── Text/
    ├── label.csv     # Video labels and metadata
    └── videos_list.json  # Complete video information
```

### Data Fields

The `label.csv` file contains:
- `ID`: Unique identifier
- `VIDEO`: Video filename
- `LABEL`: Sign language label (Vietnamese text)

## Usage

```python
from datasets import load_dataset

dataset = load_dataset("Lakeserl/SignConnect")
```

## Data Collection

Videos were collected from the official Vietnamese Sign Language Dictionary (QIPEDC) maintained by the Ministry of Education and Training of Vietnam.

## Licensing

Please refer to the original source [QIPEDC](https://qipedc.moet.gov.vn) for usage terms and conditions.

## Citation

If you use this dataset, please cite:

```
@dataset{{signconnect2024,
  title={{SignConnect - Vietnamese Sign Language Dataset}},
  author={{Lakeserl}},
  year={{2024}},
  publisher={{Hugging Face}},
  url={{https://huggingface.co/datasets/Lakeserl/SignConnect}}
}}
```

## Contact

For questions or issues, please open an issue on the dataset repository.
"""

    with open(readme_path, 'w', encoding='utf-8') as f:
        f.write(readme_content)

    logger.info(f"Created dataset card: {readme_path}")


def upload_to_huggingface(auto_upload=True):
    logger.info("=" * 60)
    logger.info("PREPARING HUGGING FACE UPLOAD")
    logger.info("=" * 60)

    if not os.path.exists(DATASET_ROOT):
        logger.error(f"Dataset directory not found: {DATASET_ROOT}")
        return False

    video_files = [f for f in os.listdir(VIDEOS_DIR) if f.endswith('.mp4')]
    video_count = len(video_files)

    logger.info("Validating sample videos...")
    sample_size = min(10, video_count)
    valid_count = 0

    for video in video_files[:sample_size]:
        video_path = os.path.join(VIDEOS_DIR, video)
        is_valid, _ = validate_video_file(video_path)
        if is_valid:
            valid_count += 1

    logger.info(f"Sample validation: {valid_count}/{sample_size} videos valid")
    logger.info(f"Total videos to upload: {video_count}")

    if video_count == 0:
        logger.warning("No videos to upload!")
        return False

    if not auto_upload:
        response = input(f"\nUpload {video_count} videos to {HF_REPO_ID}? (yes/no): ")
        if response.lower() not in ['yes', 'y']:
            logger.info("Upload cancelled by user")
            return False

    try:
        logger.info("Logging in to Hugging Face...")
        login()
        logger.info("✓ Logged in successfully")

        create_dataset_card()

        logger.info(f"Uploading dataset to {HF_REPO_ID}...")
        logger.info("This may take a while depending on dataset size...")

        upload_folder(
            folder_path=DATASET_ROOT,
            repo_id=HF_REPO_ID,
            repo_type=HF_REPO_TYPE,
            commit_message=f"Upload validated dataset with {video_count} videos"
        )

        logger.info("=" * 60)
        logger.info("✅ UPLOAD SUCCESSFUL!")
        logger.info(f"Dataset available at: https://huggingface.co/datasets/{HF_REPO_ID}")
        logger.info("=" * 60)

        return True

    except Exception as e:
        logger.error(f"❌ Upload failed: {e}", exc_info=True)
        return False


def main():
    try:
        # Disable SSL warnings for requests
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        
        download_chrome_driver()

        progress = load_progress()
        start_page = progress.get('last_page', 1)

        if start_page > 1:
            logger.info(f"Resuming from page {start_page}")

        videos = crawl_videos(start_page=start_page, max_pages=220)

        if not videos:
            logger.warning("⚠ No videos found. Check crawler.log for details.")
            logger.warning("Possible issues:")
            logger.warning("  1. Website structure changed")
            logger.warning("  2. SSL certificate issues")
            logger.warning("  3. Network connectivity problems")
            logger.warning("Check the screenshots generated in the current directory")
            return

        videos_list_path = os.path.join(TEXT_DIR, "videos_list.json")
        with open(videos_list_path, 'w', encoding='utf-8') as f:
            json.dump(videos, f, ensure_ascii=False, indent=2)
        logger.info(f"Saved video list to {videos_list_path}")

        download_all_videos(videos, max_workers=3)

        logger.info("\n✅ Crawler completed successfully!")

        print("\n" + "=" * 60)
        upload_choice = input("Do you want to upload to Hugging Face? (yes/no): ")

        if upload_choice.lower() in ['yes', 'y']:
            upload_to_huggingface(auto_upload=False)
        else:
            logger.info("Skipped Hugging Face upload")
            logger.info("You can upload later by calling: upload_to_huggingface()")

    except KeyboardInterrupt:
        logger.warning("\n⚠ Crawler interrupted by user")
    except Exception as e:
        logger.error(f"\n❌ Crawler failed: {e}", exc_info=True)


if __name__ == "__main__":
    main()