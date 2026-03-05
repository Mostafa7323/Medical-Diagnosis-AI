# -*- coding: utf-8 -*-
"""NHS Inform Web Scraper - Fixed Version"""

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
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
}

def clean_text(text):
    """Cleans text for CSV: removes newlines, multiple spaces, and non-printable chars."""
    if not text:
        return "N/A"
    # Replace all whitespace (including newlines) with a single space
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

def extract_section_content(soup, section_keywords):
    """
    Extracts content following headers that match specific keywords.
    """
    content_parts = []
    headers = soup.find_all(["h2", "h3", "h4"])

    for header in headers:
        header_text = header.get_text(" ", strip=True).lower()

        # Check if any keyword matches the header text
        if any(keyword.lower() in header_text for keyword in section_keywords):
            current = header.find_next_sibling()

            while current:
                # Stop if we hit another header of the same or higher level
                if current.name in ["h1", "h2", "h3"]:
                    break

                # Extract text from the element
                if current.name in ["p", "li", "td", "div"]:
                    if not (current.name == "div" and current.find(["h1", "h2", "h3"])):
                        text = current.get_text(" ", strip=True)
                        if text:
                            content_parts.append(text)

                elif current.name in ["ul", "ol"]:
                    items = current.find_all("li")
                    for item in items:
                        text = item.get_text(" ", strip=True)
                        if text:
                            content_parts.append(f"• {text}")

                current = current.find_next_sibling()

    if not content_parts:
        return "N/A"

    full_text = " ".join(content_parts)
    # Clean and limit to 1500 chars
    return clean_text(full_text)[:1500]

def extract_all_sections(soup):
    """Extract all relevant sections in one pass"""
    sections = {
        "Symptoms": extract_section_content(
            soup, ["symptoms", "signs", "presenting"]
        ),
        "Causes": extract_section_content(
            soup, ["causes", "reasons", "why it happens"]
        ),
        "Treatment": extract_section_content(
            soup, ["treatment", "treating", "management", "manage", "self-care", "how to cope"]
        ),
        "Prevention": extract_section_content(
            soup, ["prevention", "preventing", "reduce the risk"]
        ),
        "Complications": extract_section_content(
            soup, ["complications", "risks", "when to seek medical advice"]
        ),
        "Diagnosis": extract_section_content(
            soup, ["diagnosis", "diagnosing", "how is it diagnosed", "tests"]
        )
    }
    return sections

def main(limit=None):
    session = requests.Session()
    session.headers.update(HEADERS)

    retry_strategy = Retry(
        total=5,
        backoff_factor=2,
        status_forcelist=[429, 500, 502, 503, 504],
    )
    adapter = HTTPAdapter(max_retries=retry_strategy)
    session.mount("https://", adapter)

    print("📥 Fetching A-Z index...")
    try:
        res = session.get(AZ_INDEX_URL, timeout=30)
        res.raise_for_status()
    except Exception as e:
        print(f"Failed to fetch index: {e}")
        return

    soup = BeautifulSoup(res.text, "html.parser")
    illnesses = []

    for a in soup.find_all("a", href=True):
        href = a["href"]
        name = a.get_text(strip=True)

        if "/illnesses-and-conditions/a-to-z/" in href and len(href.split('/')) > 4:
            if href.endswith("/a-to-z/"):
                continue
            url = href if href.startswith("http") else BASE_URL + href
            illnesses.append({"name": name, "url": url})

    seen = set()
    unique_illnesses = []
    for illness in illnesses:
        if illness["url"] not in seen:
            unique_illnesses.append(illness)
            seen.add(illness["url"])

    print(f"Found {len(unique_illnesses)} unique illness pages")

    if limit:
        print(f"Limiting to {limit} pages for this run.")
        unique_illnesses = unique_illnesses[:limit]

    results = []
    for index, illness in enumerate(unique_illnesses, start=1):
        print(f"[{index}/{len(unique_illnesses)}] Scraping: {illness['name']}")
        try:
            res = session.get(illness["url"], timeout=20)
            res.raise_for_status()
            soup = BeautifulSoup(res.text, "html.parser")

            sections = extract_all_sections(soup)
            row = {
                "name": illness["name"],
                "url": illness["url"],
                **sections,
                "status": "OK"
            }
            results.append(row)
        except Exception as e:
            print(f"  ❌ Error: {e}")
            row = {
                "name": illness["name"],
                "url": illness["url"],
                "Symptoms": "N/A", "Causes": "N/A", "Treatment": "N/A",
                "Prevention": "N/A", "Complications": "N/A", "Diagnosis": "N/A",
                "status": "ERROR"
            }
            results.append(row)

        time.sleep(1)

    if results:
        fieldnames = ["name", "url", "Symptoms", "Causes", "Treatment", "Prevention", "Complications", "Diagnosis", "status"]
        with open("nhs_illnesses.csv", "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            writer.writerows(results)
        print(f"💾 Data saved to nhs_illnesses.csv")

if __name__ == "__main__":
    # You can change the limit to None for a full scrape
    main(limit=None)
