"""
Scraper: fetches source pages and extracts raw text + candidate opportunity blocks.
"""
import logging
import time
import random
from typing import Optional
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; FCVeille/1.0; +https://financeculture.fr/veille)"
}


def fetch_page(url: str, timeout: int = 20) -> Optional[str]:
    """Fetch a URL and return HTML content."""
    try:
        time.sleep(random.uniform(1.0, 2.5))
        resp = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        logger.warning(f"Failed to fetch {url}: {e}")
        return None


def extract_text(html: str, url: str = "") -> str:
    """Extract clean text using trafilatura, fallback to BeautifulSoup."""
    try:
        import trafilatura
        text = trafilatura.extract(html, include_links=False, include_images=False,
                                   favor_precision=True)
        if text and len(text) > 100:
            return text
    except Exception:
        pass
    try:
        soup = BeautifulSoup(html, "lxml")
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        return soup.get_text(separator="\n", strip=True)
    except Exception as e:
        logger.warning(f"BS4 extraction failed for {url}: {e}")
        return ""


def scrape_source(source: dict) -> list:
    """
    Scrape a source definition and return raw opportunity dicts.
    source keys: url, name, country, type, selector (optional), actif
    """
    url = source.get("url", "")
    html = fetch_page(url)
    if not html:
        return []

    results = []
    selector = source.get("selector")

    if selector:
        soup = BeautifulSoup(html, "lxml")
        blocks = soup.select(selector)
        for block in blocks[:30]:
            link_tag = block.find("a", href=True)
            link = link_tag["href"] if link_tag else ""
            if link and not link.startswith("http"):
                link = urljoin(url, link)
            title = block.get_text(strip=True)[:500]
            results.append({
                "source_name": source.get("name", ""),
                "source_url": url,
                "detail_url": link or url,
                "raw_title": title,
                "raw_text": "",
                "country": source.get("country", ""),
                "source_type": source.get("type", ""),
            })
        # Fetch detail pages for top results
        for item in results[:10]:
            if item["detail_url"] and item["detail_url"] != url:
                detail_html = fetch_page(item["detail_url"])
                if detail_html:
                    item["raw_text"] = extract_text(detail_html, item["detail_url"])
    else:
        text = extract_text(html, url)
        results.append({
            "source_name": source.get("name", ""),
            "source_url": url,
            "detail_url": url,
            "raw_title": source.get("name", ""),
            "raw_text": text,
            "country": source.get("country", ""),
            "source_type": source.get("type", ""),
        })

    return results
