# -*- coding: utf-8 -*-
"""NHS Inform Web Scraper - Improved Version"""

import requests
from bs4 import BeautifulSoup
import time
import csv
import re
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://www.nhsinform.scot"
AZ_INDEX_URL = "https://www.nhsinform.scot/illnesses-and-conditions/a-to-z/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Referer": "https://www.nhsinform.scot/",
    "Upgrade-Insecure-Requests": "1"
}

def extract_section_content(soup, section_titles):
    """
    IMPROVED: Extracts ALL content from matching sections, not just the first.
    Handles multiple sections and nested structures.
    """
    content_parts = []
    found_sections = []

    # Find all headers
    headers = soup.find_all(["h2", "h3", "h4", "h5"])

    for header in headers:
        header_text = header.get_text(" ", strip=True).lower()

        # Check if header matches any section title
        if any(title.lower() in header_text for title in section_titles):
            found_sections.append(header)
            
            # Get all content until next header of same or higher level
            current = header.find_next_sibling()
            section_content = []

            while current:
                # Stop if we hit another major header
                if current.name in ["h2", "h3", "h4"]:
                    break

                # Extract text from various elements
                if current.name in ["p", "li", "td"]:
                    text = current.get_text(" ", strip=True)
                    if text and len(text) > 5:  # Filter out very short strings
                        section_content.append(text)
                
                # Handle lists specially
                elif current.name in ["ul", "ol"]:
                    items = current.find_all("li")
                    for item in items:
                        text = item.get_text(" ", strip=True)
                        if text:
                            section_content.append(f"• {text}")
                
                # Handle divs with content
                elif current.name == "div" and current.get_text(strip=True):
                    text = current.get_text(" ", strip=True)
                    if text and len(text) > 10:
                        section_content.append(text)

                current = current.find_next_sibling()

            if section_content:
                content_parts.extend(section_content)

    # If nothing found, try alternative approach - search in main content area
    if not content_parts:
        content_parts.append("N/A")
        return "N/A"

    return " ".join(content_parts)[:1000]  # Limit to 1000 chars

def extract_all_sections(soup):
    """IMPROVED: Extract all relevant sections in one pass"""
    sections = {
        "Symptoms": extract_section_content(
            soup, ["symptoms", "signs and symptoms", "common symptoms", "sign", "presenting symptoms"]
        ),
        "Causes": extract_section_content(
            soup, ["causes", "what causes", "cause", "reasons"]
        ),
        "Treatment": extract_section_content(
            soup, ["treatment", "treating", "management", "self-care", "self care", "care"]
        ),
        "Prevention": extract_section_content(
            soup, ["prevention", "preventing", "reduce the risk", "prevention and lifestyle"]
        ),
        "Complications": extract_section_content(
            soup, ["complications", "possible complications", "when to seek medical advice"]
        ),
        "Diagnosis": extract_section_content(
            soup, ["diagnosis", "diagnosing", "how is it diagnosed", "tests"]
        )
    }
    return sections

session = requests.Session()
session.headers.update(HEADERS)

# Setup retry strategy with exponential backoff
retry_strategy = Retry(
    total=3,
    backoff_factor=5,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET"]
)

adapter = HTTPAdapter(max_retries=retry_strategy)
session.mount("https://", adapter)
session.mount("http://", adapter)

# Warm up request
print("🔥 Warming up connection...")
try:
    session.get(BASE_URL, timeout=20)
    time.sleep(2)
except Exception as e:
    print(f"⚠️ Warmup failed: {e}")

print("📥 Fetching A-Z index...")
res = session.get(AZ_INDEX_URL, timeout=20)
res.raise_for_status()
soup = BeautifulSoup(res.text, "html.parser")

illnesses = []

# IMPROVED: Extract all illness links with better filtering
for a in soup.find_all("a", href=True):
    href = a["href"]
    name = a.get_text(strip=True)

    if "/illnesses-and-conditions/" in href and name:
        # Normalize URLs
        url = href if href.startswith("http") else BASE_URL + href
        illnesses.append({"name": name, "url": url})

# IMPROVED: Deduplication happens correctly
print(f"Found {len(illnesses)} links")

seen = set()
unique_illnesses = []
for illness in illnesses:
    if illness["url"] not in seen:
        unique_illnesses.append(illness)
        seen.add(illness["url"])

illnesses = unique_illnesses
print(f"Deduplicated to {len(illnesses)} unique illness pages")

# Scrape each illness page with improved error handling
successful = 0
failed = 0

for index, illness in enumerate(illnesses, start=1):
    print(f"\n[{index}/{len(illnesses)}] Scraping: {illness['name']}")
    print(f"  URL: {illness['url']}")

    try:
        res = session.get(illness["url"], timeout=20)
        res.raise_for_status()

        soup = BeautifulSoup(res.text, "html.parser")

        # IMPROVED: Extract all sections at once
        sections = extract_all_sections(soup)
        illness.update(sections)
        illness["status"] = "OK"
        successful += 1

    except requests.exceptions.HTTPError as e:
        status_code = e.response.status_code
        print(f"  ❌ HTTP Error {status_code}")

        for key in ["Symptoms", "Causes", "Treatment", "Prevention", "Complications", "Diagnosis"]:
            illness[key] = "N/A"
        illness["status"] = f"HTTP_ERROR_{status_code}"
        failed += 1

    except requests.exceptions.Timeout:
        print(f"  ⏱️ Timeout")
        for key in ["Symptoms", "Causes", "Treatment", "Prevention", "Complications", "Diagnosis"]:
            illness[key] = "N/A"
        illness["status"] = "TIMEOUT"
        failed += 1

    except Exception as e:
        print(f"  ⚠️ Error: {str(e)[:100]}")
        for key in ["Symptoms", "Causes", "Treatment", "Prevention", "Complications", "Diagnosis"]:
            illness[key] = "N/A"
        illness["status"] = "ERROR"
        failed += 1

    # Respectful delay between requests
    time.sleep(2)

print(f"\n✅ Scraping complete: {successful} successful, {failed} failed")

# Save to CSV
if illnesses:
    with open("nhs_illnesses.csv", "w", newline="", encoding="utf-8") as f:
        keys = ["name", "url", "Symptoms", "Causes", "Treatment", "Prevention", "Complications", "Diagnosis", "status"]
        writer = csv.DictWriter(f, fieldnames=keys, restval="N/A")
        writer.writeheader()
        writer.writerows(illnesses)
    print(f"💾 Data saved to nhs_illnesses.csv")
