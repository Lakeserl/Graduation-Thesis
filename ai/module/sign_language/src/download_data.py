"""
QIPEDC Video Crawler - IMPROVED VERSION
Fixes:
- Better pagination handling
- Proper error recovery
- Progress tracking
- Duplicate detection
- Resume capability
"""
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

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('../crawler.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Configuration
BASE_URL = "https://qipedc.moet.gov.vn"
CHROME_DRIVER_URL = "https://storage.googleapis.com/chrome-for-testing-public/131.0.6778.87/linux64/chromedriver-linux64.zip"
CHROME_DRIVER_PATH = "../chromedriver-linux64/chromedriver"
VIDEOS_DIR = "../Dataset/Videos"
TEXT_DIR = "../Dataset/Text"
CSV_PATH = os.path.join(TEXT_DIR, "label.csv")
PROGRESS_FILE = os.path.join(TEXT_DIR, "crawl_progress.json")

# Thread-safe locks
csv_lock = threading.Lock()
progress_lock = threading.Lock()

# Create directories
os.makedirs(VIDEOS_DIR, exist_ok=True)
os.makedirs(TEXT_DIR, exist_ok=True)


def download_chrome_driver():
    """Download ChromeDriver if not exists"""
    if os.path.exists(CHROME_DRIVER_PATH):
        logger.info("ChromeDriver already exists")
        return

    try:
        logger.info("Downloading ChromeDriver...")
        urllib.request.urlretrieve(CHROME_DRIVER_URL, 'chromedriver-linux64.zip')

        with zipfile.ZipFile('chromedriver-linux64.zip', 'r') as zip_ref:
            zip_ref.extractall()

        os.remove('chromedriver-linux64.zip')
        os.chmod(CHROME_DRIVER_PATH, 0o755)
        logger.info("ChromeDriver downloaded successfully!")
    except Exception as e:
        logger.error(f"Failed to download ChromeDriver: {e}")
        raise


def load_progress():
    """Load crawling progress"""
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            return json.load(f)
    return {'last_page': 0, 'downloaded_videos': set(), 'failed_videos': []}


def save_progress(progress):
    """Save crawling progress"""
    with progress_lock:
        # Convert set to list for JSON serialization
        progress_copy = progress.copy()
        progress_copy['downloaded_videos'] = list(progress_copy['downloaded_videos'])

        with open(PROGRESS_FILE, 'w') as f:
            json.dump(progress_copy, f, indent=2)


def init_csv():
    """Initialize CSV file"""
    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH, 'w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow(["ID", "VIDEO", "LABEL"])
        logger.info("Created new CSV file")


def add_to_csv(video_id, filename, label):
    """Add entry to CSV file (thread-safe)"""
    with csv_lock:
        with open(CSV_PATH, 'a', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow([video_id, filename, label])


def get_existing_videos():
    """Get list of already downloaded videos"""
    if not os.path.exists(CSV_PATH):
        return set()

    existing = set()
    with open(CSV_PATH, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            existing.add(row['VIDEO'])

    return existing


def scrape_page(driver, page_num):
    """
    Scrape videos from a single page
    Returns: list of video metadata
    """
    videos = []

    try:
        # Wait for video grid to load
        logger.info(f"Scraping page {page_num}...")
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "section"))
        )

        # Try multiple selectors for videos
        selectors = [
            "section:nth-of-type(2) > div:nth-of-type(2) > div:nth-of-type(1) > a",
            "div.video-grid a",  # Generic fallback
            "a[href*='videos']"  # Another fallback
        ]

        video_elements = []
        for selector in selectors:
            try:
                video_elements = driver.find_elements(By.CSS_SELECTOR, selector)
                if video_elements:
                    logger.info(f"Found {len(video_elements)} videos using selector: {selector}")
                    break
            except Exception as e:
                logger.debug(f"Selector failed: {selector} - {e}")
                continue

        if not video_elements:
            logger.warning(f"No videos found on page {page_num}")
            return videos

        # Extract video information
        for idx, vid_elem in enumerate(video_elements, 1):
            try:
                # Get label
                label_elem = vid_elem.find_element(By.CSS_SELECTOR, "p")
                label = label_elem.text.strip()

                if not label:
                    logger.warning(f"Empty label for video {idx} on page {page_num}")
                    continue

                # Get thumbnail URL to extract video ID
                img_elem = vid_elem.find_element(By.CSS_SELECTOR, "img")
                thumbs_url = img_elem.get_attribute("src")

                # Extract video ID from thumbnail URL
                video_id = thumbs_url.replace("https://qipedc.moet.gov.vn/thumbs/", "").replace(".png", "")
                video_url = f"{BASE_URL}/videos/{video_id}.mp4"

                videos.append({
                    'video_id': video_id,
                    'label': label,
                    'video_url': video_url,
                    'page': page_num
                })

            except Exception as e:
                logger.warning(f"Error extracting video {idx} on page {page_num}: {e}")
                continue

        logger.info(f"Successfully scraped {len(videos)} videos from page {page_num}")
        return videos

    except TimeoutException:
        logger.error(f"Timeout waiting for page {page_num} to load")
        return videos
    except Exception as e:
        logger.error(f"Error scraping page {page_num}: {e}")
        return videos


def navigate_to_page(driver, target_page):
    """
    Navigate to a specific page number
    Returns: True if successful, False otherwise
    """
    try:
        # Find pagination buttons
        buttons = driver.find_elements(By.CSS_SELECTOR, "button")

        # Try to find and click the target page button
        for btn in buttons:
            try:
                btn_text = btn.text.strip()
                if btn_text == str(target_page):
                    btn.click()
                    time.sleep(2)  # Wait for page load
                    logger.info(f"Navigated to page {target_page}")
                    return True
            except Exception as e:
                continue

        # If direct page button not found, try "Next" button
        for btn in buttons:
            try:
                aria_label = btn.get_attribute("aria-label")
                if aria_label and "next" in aria_label.lower():
                    btn.click()
                    time.sleep(2)
                    logger.info(f"Clicked 'Next' button")
                    return True
            except Exception as e:
                continue

        logger.warning(f"Could not navigate to page {target_page}")
        return False

    except Exception as e:
        logger.error(f"Error navigating to page {target_page}: {e}")
        return False


def crawl_videos(start_page=1, max_pages=220):
    """
    Main crawling function
    """
    logger.info("=" * 60)
    logger.info("STARTING VIDEO CRAWLER")
    logger.info("=" * 60)

    # Setup Chrome options
    options = Options()
    options.add_argument('--headless')  # Run in background
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-gpu')
    options.add_argument('--window-size=1920,1080')
    options.add_argument('--disable-blink-features=AutomationControlled')

    # Initialize driver
    service = Service(CHROME_DRIVER_PATH)
    driver = webdriver.Chrome(service=service, options=options)

    all_videos = []

    try:
        # Navigate to dictionary page
        driver.get(f"{BASE_URL}/dictionary")
        logger.info("Connected to QIPEDC dictionary")
        time.sleep(3)

        # Crawl pages
        current_page = start_page
        consecutive_failures = 0

        while current_page <= max_pages:
            # Scrape current page
            videos = scrape_page(driver, current_page)

            if videos:
                all_videos.extend(videos)
                consecutive_failures = 0
            else:
                consecutive_failures += 1
                logger.warning(f"Failed to scrape page {current_page} ({consecutive_failures} consecutive failures)")

                # Stop if too many consecutive failures
                if consecutive_failures >= 3:
                    logger.error("Too many consecutive failures. Stopping crawler.")
                    break

            # Try to navigate to next page
            if current_page < max_pages:
                success = navigate_to_page(driver, current_page + 1)
                if not success:
                    logger.warning("Could not navigate to next page. Stopping.")
                    break

            current_page += 1
            time.sleep(1)  # Be respectful to the server

        logger.info(f"Crawling completed. Found {len(all_videos)} videos total")

    except Exception as e:
        logger.error(f"Critical error during crawling: {e}")
        driver.save_screenshot("error_screenshot.png")

    finally:
        driver.quit()

    return all_videos


def download_video(video_data, progress):
    """
    Download a single video
    Returns: (success, video_id, filename)
    """
    video_id = video_data['video_id']
    video_url = video_data['video_url']
    label = video_data['label']
    filename = f"{video_id}.mp4"
    output_path = os.path.join(VIDEOS_DIR, filename)

    # Check if already downloaded
    if filename in progress['downloaded_videos']:
        logger.debug(f"Skipping {filename} (already downloaded)")
        return True, video_id, filename

    if os.path.exists(output_path):
        logger.info(f"Skipping {filename} (file exists)")
        add_to_csv(video_id, filename, label)
        progress['downloaded_videos'].add(filename)
        return True, video_id, filename

    try:
        logger.info(f"Downloading: {filename}")
        response = requests.get(video_url, stream=True, timeout=30)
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

        # Add to CSV
        add_to_csv(video_id, filename, label)

        # Update progress
        progress['downloaded_videos'].add(filename)

        logger.info(f"✓ Downloaded: {filename}")
        return True, video_id, filename

    except Exception as e:
        logger.error(f"✗ Failed to download {filename}: {e}")

        # Clean up partial download
        if os.path.exists(output_path):
            os.remove(output_path)

        # Track failure
        progress['failed_videos'].append({
            'video_id': video_id,
            'filename': filename,
            'error': str(e)
        })

        return False, video_id, filename


def download_all_videos(videos, max_workers=3):
    """
    Download all videos with parallel execution
    """
    logger.info("=" * 60)
    logger.info(f"STARTING DOWNLOAD: {len(videos)} videos")
    logger.info("=" * 60)

    # Initialize CSV
    init_csv()

    # Load progress
    progress = load_progress()
    progress['downloaded_videos'] = set(progress.get('downloaded_videos', []))

    # Filter out already downloaded videos
    remaining_videos = [
        v for v in videos
        if f"{v['video_id']}.mp4" not in progress['downloaded_videos']
    ]

    if remaining_videos:
        logger.info(f"Remaining videos to download: {len(remaining_videos)}")
    else:
        logger.info("All videos already downloaded!")
        return

    # Download with thread pool
    success_count = 0
    fail_count = 0

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_video = {
            executor.submit(download_video, video, progress): video
            for video in remaining_videos
        }

        # Process completed downloads
        with tqdm(total=len(remaining_videos), desc="Overall Progress") as pbar:
            for future in as_completed(future_to_video):
                success, video_id, filename = future.result()

                if success:
                    success_count += 1
                else:
                    fail_count += 1

                pbar.update(1)
                pbar.set_postfix({
                    'success': success_count,
                    'failed': fail_count
                })

                # Save progress periodically
                if (success_count + fail_count) % 10 == 0:
                    save_progress(progress)

    # Final progress save
    save_progress(progress)

    # Summary
    logger.info("=" * 60)
    logger.info("DOWNLOAD COMPLETED")
    logger.info(f"  Success: {success_count}")
    logger.info(f"  Failed: {fail_count}")
    logger.info(f"  Total: {success_count + fail_count}")
    logger.info(f"  Videos directory: {VIDEOS_DIR}")
    logger.info(f"  Labels file: {CSV_PATH}")
    logger.info("=" * 60)


def main():
    """Main entry point"""
    try:
        # Download ChromeDriver
        download_chrome_driver()

        # Load progress
        progress = load_progress()
        start_page = progress.get('last_page', 1)

        if start_page > 1:
            logger.info(f"Resuming from page {start_page}")

        # Crawl videos
        videos = crawl_videos(start_page=start_page, max_pages=220)

        if not videos:
            logger.warning("⚠ No videos found. Check crawler.log for details.")
            return

        # Save video list
        videos_list_path = os.path.join(TEXT_DIR, "videos_list.json")
        with open(videos_list_path, 'w', encoding='utf-8') as f:
            json.dump(videos, f, ensure_ascii=False, indent=2)
        logger.info(f"Saved video list to {videos_list_path}")

        # Download videos
        download_all_videos(videos, max_workers=3)

        logger.info("\n✅ Crawler completed successfully!")

    except KeyboardInterrupt:
        logger.warning("\n⚠ Crawler interrupted by user")
    except Exception as e:
        logger.error(f"\n❌ Crawler failed: {e}", exc_info=True)


if __name__ == "__main__":
    main()