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
from concurrent.futures import ThreadPoolExecutor
import threading
import time

BASE_URL = "https://qipedc.moet.gov.vn"
chrome_driver_url = "https://storage.googleapis.com/chrome-for-testing-public/142.0.7444.175/linux64/chromedriver-linux64.zip"
chrome_driver_path = "chromedriver-linux64/chromedriver"
videos_dir = "Dataset/Videos"
text_dir = "Dataset/Text"
os.makedirs(videos_dir, exist_ok=True)
os.makedirs(text_dir, exist_ok=True)
csv_path = os.path.join(text_dir, "label.csv")
csv_lock = threading.Lock()


def download_chrome_driver():
    if not os.path.exists(chrome_driver_path):
        print("Downloading ChromeDriver...")
        urllib.request.urlretrieve(chrome_driver_url, 'chromedriver-linux64.zip')
        with zipfile.ZipFile('chromedriver-linux64.zip', 'r') as zip_ref:
            zip_ref.extractall()
        os.remove('chromedriver-linux64.zip')
        os.chmod(chrome_driver_path, 0o775)
        print("ChromeDriver downloaded successfully!")


def handle_recursive_scrapping(video_list: list, driver, page_num=1):
    """Scrape videos from current page"""
    try:
        # Wait for video grid to load
        WebDriverWait(driver, 10).until(
            EC.presence_of_all_elements_located(
                (By.CSS_SELECTOR, "section:nth-of-type(2) > div:nth-of-type(2) > div:nth-of-type(1) > a")
            )
        )

        vids = driver.find_elements(By.CSS_SELECTOR,
                                    "section:nth-of-type(2) > div:nth-of-type(2) > div:nth-of-type(1) > a")
        print(f"Page {page_num}: Found {len(vids)} videos")

        for vid in vids:
            try:
                label = vid.find_element(By.CSS_SELECTOR, "p").text
                thumbs_url = vid.find_element(By.CSS_SELECTOR, "img").get_attribute("src")
                video_id = thumbs_url.replace("https://qipedc.moet.gov.vn/thumbs/", "").replace(".png", "")
                video_url = f"{BASE_URL}/videos/{video_id}.mp4"
                item = {'label': label, 'video_url': video_url}
                video_list.append(item)
            except Exception as e:
                print(f"Error extracting video info: {e}")
                continue

        return len(vids)
    except TimeoutException:
        print(f"Timeout waiting for videos on page {page_num}")
        return 0


def click_next_page(driver, button_selector, page_num):
    """Try to click pagination button with retry logic"""
    max_retries = 3
    for attempt in range(max_retries):
        try:
            # Wait for button to be clickable
            button = WebDriverWait(driver, 5).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, button_selector))
            )
            button.click()
            time.sleep(2)  # Wait for page to load
            return True
        except (TimeoutException, NoSuchElementException) as e:
            if attempt < max_retries - 1:
                print(f"Retry {attempt + 1}/{max_retries} clicking button on page {page_num}")
                time.sleep(1)
            else:
                print(f"Failed to click button on page {page_num}: {e}")
                return False
    return False


def csv_init():
    if not os.path.exists(csv_path):
        with open(csv_path, 'w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow(["ID", "VIDEO", "LABEL"])


def add_to_csv(id, video, label):
    with csv_lock:
        with open(csv_path, 'a', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow([id, video, label])


def download_video(video_data):
    video_url = video_data.get('video_url')
    label = video_data.get('label')
    filename = os.path.basename(urlparse(video_url).path)
    output_path = os.path.join(videos_dir, filename)

    if os.path.exists(output_path):
        print(f"Skip: {filename}")
        return

    try:
        print(f"Downloading: {filename}")
        response = requests.get(video_url, stream=True, timeout=30)
        response.raise_for_status()
        total_size = int(response.headers.get('content-length', 0))

        with open(output_path, 'wb') as file, tqdm(
                desc=f"Progress {filename}",
                total=total_size,
                unit='B',
                unit_scale=True,
                unit_divisor=1024,
                ncols=100
        ) as bar:
            for data in response.iter_content(chunk_size=8192):
                size = file.write(data)
                bar.update(size)

        id = sum(1 for _ in open(csv_path, encoding='utf-8'))
        add_to_csv(id, filename, label)
        print(f"Completed: {filename}")

    except Exception as e:
        print(f"Error downloading {filename}: {str(e)}")
        if os.path.exists(output_path):
            os.remove(output_path)


def crawl_videos():
    print("=" * 60)
    print("CRAWLING VIDEOS FROM QIPEDC")
    print("=" * 60)

    options = Options()
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-gpu')
    options.add_argument('--window-size=1920,1080')

    service = Service(chrome_driver_path)
    driver = webdriver.Chrome(service=service, options=options)
    videos = []

    try:
        driver.get("https://qipedc.moet.gov.vn/dictionary")
        print("✓ Connected to dictionary website")
        time.sleep(3)  # Initial page load

        # Scrape first page
        count = handle_recursive_scrapping(videos, driver, page_num=1)
        if count == 0:
            print("⚠ No videos found on first page. Website structure may have changed.")
            print("Taking screenshot for debugging...")
            driver.save_screenshot("debug_page1.png")
            return videos

        # Try to navigate through pages
        # First, check if pagination exists
        try:
            pagination = driver.find_elements(By.CSS_SELECTOR, "button")
            print(f"Found {len(pagination)} buttons on page")

            # Debug: print button texts
            for i, btn in enumerate(pagination[:10], 1):
                try:
                    print(f"Button {i}: text='{btn.text}' | aria-label='{btn.get_attribute('aria-label')}'")
                except:
                    pass
        except Exception as e:
            print(f"Error checking pagination: {e}")

        # Try different pagination strategies
        page_num = 2
        max_pages = 220  # Adjust based on actual site

        while page_num <= max_pages:
            # Strategy 1: Try "Next" button
            next_selectors = [
                "button[aria-label='Next']",
                "button:contains('Next')",
                "button.next",
                "a.next",
            ]

            clicked = False
            for selector in next_selectors:
                if click_next_page(driver, selector, page_num):
                    clicked = True
                    break

            if not clicked:
                # Strategy 2: Try page number button
                page_selector = f"button:contains('{page_num}')"
                if not click_next_page(driver, page_selector, page_num):
                    print(f"Could not navigate to page {page_num}. Stopping.")
                    break

            # Scrape current page
            count = handle_recursive_scrapping(videos, driver, page_num)
            if count == 0:
                print(f"No videos found on page {page_num}. Stopping.")
                break

            page_num += 1
            time.sleep(1)  # Be nice to the server

    except Exception as e:
        print(f"Critical error during crawling: {e}")
        driver.save_screenshot("error_screenshot.png")

    finally:
        driver.quit()
        print(f"\n{'=' * 60}")
        print(f"CRAWLING COMPLETED: Found {len(videos)} videos total")
        print(f"{'=' * 60}\n")
        return videos


def main():
    download_chrome_driver()
    videos = crawl_videos()

    if not videos:
        print("⚠ No videos found. Check debug screenshots.")
        return

    print(f"\n{'=' * 60}")
    print(f"STARTING DOWNLOAD: {len(videos)} videos")
    print(f"{'=' * 60}\n")

    csv_init()

    with ThreadPoolExecutor(max_workers=3) as executor:
        executor.map(download_video, videos)

    print(f"\n{'=' * 60}")
    print(f"DOWNLOAD COMPLETED")
    print(f"Videos saved to: {videos_dir}")
    print(f"Labels saved to: {csv_path}")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()