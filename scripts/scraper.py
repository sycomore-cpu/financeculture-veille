"""
Scraper: fetches source pages and extracts raw text.
Now also provides web_search() for discovery.
"""
import logging
import time
import random
import urllib.parse
from typing import Optional
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; FCVeille/2.0; +https://financeculture.fr/veille)"
    )
}


def fetch_page(url: str, timeout: int = 20) -> Optional[str]:
    """Fetch a URL and return HTML content."""
    try:
        time.sleep(random.uniform(0.8, 2.0))
        resp = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        logger.warning("Failed to fetch %s: %s", url, e)
        return None


def extract_text(html: str, url: str = "") -> str:
    """Extract clean text using trafilatura, fallback to BeautifulSoup."""
    try:
        import trafilatura
        text = trafilatura.extract(
            html, include_links=False, include_images=False, favor_precision=False
        )
        if text and len(text) > 150:
            return text
    except Exception:
        pass
    try:
        soup = BeautifulSoup(html, "lxml")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        return soup.get_text(separator="\n", strip=True)
    except Exception as e:
        logger.warning("BS4 extraction failed for %s: %s", url, e)
        return ""


def scrape_source(source: dict) -> list:
    """
    Scrape a source definition and return raw item dicts.
    Each item has: source_name, source_url, raw_text.
    """
    url = source.get("url", "")
    html = fetch_page(url)
    if not html:
        return []

    text = extract_text(html, url)
    results = [{
        "source_name": source.get("name", ""),
        "source_url": url,
        "raw_text": text,
        "country": source.get("country", ""),
        "source_type": source.get("type", ""),
        "default_secteurs": source.get("secteurs", []),
    }]

    # If a CSS selector is defined, also fetch linked detail pages
    selector = source.get("selector")
    if selector:
        soup = BeautifulSoup(html, "lxml")
        for block in soup.select(selector)[:8]:
            link_tag = block.find("a", href=True)
            if not link_tag:
                continue
            link = link_tag["href"]
            if not link.startswith("http"):
                link = urljoin(url, link)
            if link == url:
                continue
            detail_html = fetch_page(link)
            if detail_html:
                detail_text = extract_text(detail_html, link)
                if detail_text:
                    results.append({
                        "source_name": source.get("name", ""),
                        "source_url": link,
                        "raw_text": detail_text,
                        "country": source.get("country", ""),
                        "source_type": source.get("type", ""),
                        "default_secteurs": source.get("secteurs", []),
                    })

    return results


def web_search(query: str, max_results: int = 8) -> list:
    """
    Search DuckDuckGo HTML and return list of {title, url}.
    Used for discovery mode.
    """
    search_url = (
        "https://html.duckduckgo.com/html/?q="
        + urllib.parse.quote(query)
    )
    try:
        resp = requests.get(search_url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        results = []
        for a in soup.select(".result__a")[:max_results]:
            href = a.get("href", "")
            # DuckDuckGo wraps real URLs in redirect params
            if "uddg=" in href:
                href = urllib.parse.unquote(href.split("uddg=")[-1].split("&")[0])
            if href.startswith("http"):
                results.append({"title": a.get_text(strip=True), "url": href})
        return results
    except Exception as e:
        logger.warning("Web search failed for \'%s\': %s", query, e)
        return []
