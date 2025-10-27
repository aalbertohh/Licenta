import os
import requests
import csv
import time
import logging
from datetime import datetime
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import WebDriverException, TimeoutException
from urllib3.exceptions import NewConnectionError

# UTILITIES
def is_number(s):
    """Check if a string is a number."""
    try:
        float(s)  
        return True
    except ValueError:
        return False

def print_progress(current, total):
    """Print progress percentage."""
    progress = (current / total) * 100
    logging.info(f"Progress: {progress:.2f}%")

def get_main_page():
    """
    Main function to scrape the main page and initiate detailed scraping.
    """
    now = datetime.now()
    run_timestamp = now.strftime("%Y%m%d_%H%M%S")
    dir_name = f"Tenis_Data_{run_timestamp}"

    os.makedirs(dir_name, exist_ok=True)
    
    csv_filename = os.path.join(dir_name, 'data.csv')
    log_filename = os.path.join(dir_name, 'log.txt')
    
    logging.basicConfig(
        filename=log_filename,
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

    logging.info('Starting the scraping process.')

    main_url = 'https://www.tennisabstract.com/charting/meta.html'
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    session = requests.Session()
    try:
        response = session.get(main_url, headers=headers, timeout=30)
        response.raise_for_status()
        logging.info(f"Successfully accessed the main page: {main_url}")
    except requests.RequestException as e:
        logging.error(f"Failed to access the main page: {main_url}. Error: {e}")
        return

    soup = BeautifulSoup(response.content, 'html.parser')
    
    tables = soup.find_all('table')

    names = []
    links_of_names = []

    for table in tables[:-1]:
        name_tags = table.find_all('a', href=True)

        for name_tag in name_tags:
            name = name_tag.get_text().replace('\u00a0', ' ')
            link = name_tag.get('href')
            
            if len(name) > 5:
                names.append(name)

            if not is_number(name) and len(name) <= 4:
                links_of_names.append(f"https://www.tennisabstract.com/charting/{link}")

    total_urls = len(links_of_names)  
    logging.info(f"Total URLs to process: {total_urls}")
    current_progress = 0  

    for the_url in links_of_names:
        logging.info(f"Processing URL: {the_url}")
        scrape_data_with_selenium(the_url, csv_filename)
        current_progress += 1
        print_progress(current_progress, total_urls)  

    logging.info(f"Total links processed: {len(links_of_names)}")

def scrape_data_with_selenium(url, csv_filename, retries=3, wait_time=10):
    """
    Scrape data from a given URL using Selenium WebDriver.
    
    Args:
        url (str): The URL to scrape.
        csv_filename (str): The name of the CSV file to store the scraped data.
        retries (int): Number of retries for failed requests.
        wait_time (int): Number of seconds to wait between retries.
    """
    options = webdriver.ChromeOptions()
    options.add_argument('--headless')  
    driver = webdriver.Chrome(options=options)
    
    data_rows = []  
    count = 0  
    game_title = "Unknown" 
    
    for attempt in range(retries):
        try:
            logging.info(f"Attempt {attempt + 1} for URL: {url}")
            driver.get(url)
            
            pointlog_element = WebDriverWait(driver, 30).until(
                EC.presence_of_element_located((By.ID, "pointlog"))
            )

            pointlog_element.click()

            WebDriverWait(driver, 30).until(
                EC.presence_of_element_located((By.ID, "pointlog"))
            )

            WebDriverWait(driver, 30).until(
                EC.visibility_of_element_located((By.ID, "forecast"))
            )

            pointlog_html = pointlog_element.get_attribute('innerHTML')

            soup = BeautifulSoup(driver.page_source, 'html.parser')
            
            num = 0
            current_row = []  

            game_title = soup.find("h2").get_text()

            forecast_span = soup.find('span', id='forecast')
            if (forecast_span):
                tables = forecast_span.find_all('table')
                for table in tables:
                    rows = table.find_all('tr')
                    for row in rows:
                        cols = row.find_all(['td', 'th'])
                        for col in cols:
                            num += 1
                            if col.find('b') and num % 5 == 0:
                                cell_data = col.find('b').get_text().strip()
                            else:
                                cell_data = col.get_text().strip()
                            
                            if cell_data:
                                current_row.append(cell_data)
                            
                            if len(current_row) == 5:
                                data_rows.append(current_row)
                                current_row = []
                        
                        if current_row:
                            data_rows.append(current_row)
                            current_row = []

            else:
                logging.error("Error: 'forecast' span not found after waiting.")
            break  
        
        except (WebDriverException, TimeoutException, NewConnectionError) as e:
            logging.error(f"Attempt {attempt + 1} failed for URL {url}: {e}")
            time.sleep(wait_time) 
        
        finally:
            count += 1
            driver.quit()
    
    try:
        with open(csv_filename, 'a', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow([f"{game_title}"])
            writer.writerows(data_rows)
        logging.info(f"Data written to '{csv_filename}' successfully for URL: {url}")
    except Exception as e:
        logging.error(f"Failed to write data to '{csv_filename}' for URL: {url}. Error: {e}")

if __name__ == "__main__":
    get_main_page()
