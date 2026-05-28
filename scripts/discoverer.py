"""
Monthly source discoverer: finds new cultural funding sites via web search.
Updates ecosystem/ YAML maps progressively.
"""
import logging
import time
import yaml
from pathlib import Path
from datetime import datetime

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; FCDiscoverer/1.0)"}

_kw_path = Path(__file__).parent.parent / "config" / "keywords.yaml"
with open(_kw_path, encoding="utf-8") as f:
    KEYWORDS = yaml.safe_load(f)

REGIONS = [
    {"name": "senegal",  "country": "sénégal",       "queries": ["financement culture sénégal", "appel projets culturels dakar"]},
    {"name": "cdi",      "country": "côte d'ivoire", "queries": ["financement culture côte d'ivoire", "subvention arts abidjan"]},
    {"name": "maroc",    "country": "maroc",          "queries": ["financement culture maroc", "appel projets culturels casablanca"]},
    {"name": "cameroun", "country": "cameroun",       "queries": ["financement culture cameroun", "fonds artistique cameroun"]},
    {"name": "burkina",  "country": "burkina faso",   "queries": ["financement culture burkina faso"]},
    {"name": "mali",     "country": "mali",           "queries": ["financement culture mali"]},
]


def _ddg_search(query: str) -> list:
    """DuckDuckGo HTML search — no API key needed."""
    try:
        time.sleep(2)
        resp = requests.get("https://html.duckduckgo.com/html/",
                            params={"q": query}, headers=HEADERS, timeout=20)
        soup = BeautifulSoup(resp.text, "lxml")
        return [
            {"url": a["href"], "title": a.get_text(strip=True)}
            for a in soup.select(".result__title a")
            if a.get("href","").startswith("http") and "duckduckgo" not in a.get("href","")
        ][:10]
    except Exception as e:
        logger.warning(f"Search failed '{query}': {e}")
        return []


def _is_relevant(url: str, title: str) -> bool:
    text = (url + " " + title).lower()
    pos = KEYWORDS.get("discovery_positive", [])
    neg = KEYWORDS.get("discovery_negative", [])
    return any(k.lower() in text for k in pos) and not any(k.lower() in text for k in neg)


def _load_eco(region: str) -> dict:
    p = Path(__file__).parent.parent / "ecosystem" / f"{region}.yaml"
    if p.exists():
        with open(p, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {"sources": [], "structures": {}, "last_updated": None}


def _save_eco(region: str, data: dict):
    p = Path(__file__).parent.parent / "ecosystem" / f"{region}.yaml"
    p.parent.mkdir(exist_ok=True)
    data["last_updated"] = datetime.now().strftime("%Y-%m-%d")
    with open(p, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, default_flow_style=False)


def discover_new_sources() -> dict:
    summary = {"regions": {}, "total_new": 0}
    for region in REGIONS:
        eco = _load_eco(region["name"])
        existing_urls = {s.get("url","") for s in eco.get("sources", [])}
        new_sources = []
        for query in region["queries"][:2]:
            for r in _ddg_search(query):
                if r["url"] not in existing_urls and _is_relevant(r["url"], r["title"]):
                    new_sources.append({
                        "url":        r["url"],
                        "name":       r["title"][:100],
                        "country":    region["country"],
                        "discovered": datetime.now().strftime("%Y-%m-%d"),
                        "validated":  False,
                        "confidence": 0,
                        "scrape_count": 0,
                    })
                    existing_urls.add(r["url"])
        if new_sources:
            eco.setdefault("sources", []).extend(new_sources)
            _save_eco(region["name"], eco)
        summary["regions"][region["name"]] = len(new_sources)
        summary["total_new"] += len(new_sources)
        logger.info(f"{region['name']}: {len(new_sources)} new candidates")
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    r = discover_new_sources()
    print(f"Done: {r['total_new']} new candidates")
    for region, n in r["regions"].items():
        print(f"  {region}: {n}")
