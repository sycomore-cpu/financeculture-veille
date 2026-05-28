"""
Finance Culture — Veille Opportunités v2
Orchestrateur: scrape → extract (Gemini) → deduplicate → import → report
Runs Mon & Thu via GitHub Actions.
"""
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("veille")

sys.path.insert(0, str(Path(__file__).parent))
from scraper      import scrape_source, web_search
from extractor    import extract
from deduplicator import filter_new
from importer     import get_existing_opportunities, import_batch
from reporter     import send_report

SOURCES_DIR = Path(__file__).parent.parent / "sources"
CONFIG_PATH  = Path(__file__).parent.parent / "config" / "keywords.yaml"
AUTO_THRESHOLD = 85   # score >= 85 → auto-import, else pending review


def load_sources() -> list:
    sources = []
    for path in sorted(SOURCES_DIR.glob("*.yaml")):
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f)
            if data and "sources" in data:
                sources.extend(data["sources"])
        except Exception as e:
            logger.warning("Failed to load %s: %s", path, e)
    return [s for s in sources if s.get("actif", True)]


def load_search_queries() -> list:
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            config = yaml.safe_load(f)
        return config.get("search_queries", [])
    except Exception:
        return []


def normalize(opp: dict, source: dict) -> dict:
    """Map Gemini output → import API payload."""
    description = (opp.get("description") or "").strip()
    return {
        "titre":            opp.get("titre", ""),
        "organisme":        opp.get("organisme") or source.get("source_name", ""),
        "type":             opp.get("type"),
        "description":      description,
        "secteurs":         opp.get("secteurs") or source.get("default_secteurs", []),
        "pays_eligibles":   opp.get("pays_eligibles", []),
        "stade_requis":     opp.get("stade_requis"),
        "difficulte":       opp.get("difficulte", "moyenne"),
        "montant_raw":      opp.get("montant_raw"),
        "deadline":         opp.get("deadline"),
        "lien_externe":     opp.get("url_candidature") or source.get("source_url", "") or None,
        "source_url":       source.get("source_url", ""),
        "confidence_score": int(opp.get("confidence_score", 50)),
        "statut":           "auto_imported" if int(opp.get("confidence_score", 50)) >= AUTO_THRESHOLD else "pending",
    }


def process_source(source_def: dict, existing: list, gemini_key: str) -> dict:
    """Scrape one source, extract with Gemini, return stats."""
    name = source_def.get("name", source_def.get("url", "?"))
    result = {"source": name, "scraped": 0, "extracted": 0, "imported": 0,
              "pending": 0, "duplicates": 0, "errors": 0}

    logger.info("▶ %s", name)

    try:
        items = scrape_source(source_def)
    except Exception as e:
        logger.error("  Scrape failed: %s", e)
        result["errors"] += 1
        return result

    all_opps = []
    for item in items:
        result["scraped"] += 1
        opps = extract(item["raw_text"], item["source_url"], item["source_name"], gemini_key)
        for opp in opps:
            all_opps.append(normalize(opp, item))

    result["extracted"] = len(all_opps)

    new_opps, dup_opps = filter_new(all_opps, existing)
    result["duplicates"] = len(dup_opps)

    if new_opps:
        ir = import_batch(new_opps)
        auto_count    = sum(1 for o in new_opps if o["statut"] == "auto_imported")
        pending_count = sum(1 for o in new_opps if o["statut"] == "pending")
        result["imported"] = len(ir.get("imported", []))
        result["pending"]  = pending_count
        result["errors"]  += len(ir.get("failed", []))
        # Add imported to existing to avoid re-importing in same run
        for o in new_opps:
            existing.append({"titre": o["titre"], "organisme": o.get("organisme",""),
                              "url": o.get("lien_externe","")})

    logger.info(
        "  → %d extraites | %d nouvelles | %d doublons | %d importées | %d en attente",
        result["extracted"], len(new_opps), result["duplicates"],
        result["imported"], result["pending"],
    )
    return result


def run_discovery(queries: list, known_urls: set, existing: list, gemini_key: str) -> int:
    """Search web, scrape new URLs, extract with Gemini."""
    seen = set(known_urls)
    total_imported = 0

    for query in queries:
        logger.info("🔍 Recherche : %s", query)
        hits = web_search(query, max_results=6)

        for hit in hits:
            url = hit["url"]
            if url in seen:
                continue
            seen.add(url)

            from scraper import fetch_page, extract_text
            html = fetch_page(url)
            if not html:
                continue
            text = extract_text(html, url)
            opps_raw = extract(text, url, hit["title"], gemini_key)
            opps = [normalize(o, {"source_url": url, "source_name": hit["title"],
                                   "default_secteurs": []}) for o in opps_raw]
            new_opps, _ = filter_new(opps, existing)
            if new_opps:
                ir = import_batch(new_opps)
                n = len(ir.get("imported", []))
                total_imported += n
                logger.info("  ✓ %d nouvelle(s) importée(s) depuis %s", n, url[:60])
                for o in new_opps:
                    existing.append({"titre": o["titre"], "organisme": o.get("organisme",""),
                                     "url": o.get("lien_externe","")})
            time.sleep(1.5)

    return total_imported


def run() -> dict:
    logger.info("=== FC Veille v2 — Démarrage ===")
    start   = datetime.now()
    gemini_key = os.environ["GEMINI_API_KEY"]

    sources  = load_sources()
    existing = get_existing_opportunities()
    logger.info("%d sources actives | %d opportunités existantes", len(sources), len(existing))

    all_results  = []
    known_urls   = {s.get("url", "") for s in sources}

    for src in sources:
        try:
            r = process_source(src, existing, gemini_key)
            all_results.append(r)
        except Exception as e:
            logger.error("Erreur source [%s]: %s", src.get("name","?"), e)
        time.sleep(2)

    # Discovery via web search (same run)
    queries = load_search_queries()
    discovery_imported = 0
    if queries:
        logger.info("=== Discovery (%d requêtes) ===", len(queries))
        try:
            discovery_imported = run_discovery(queries, known_urls, existing, gemini_key)
        except Exception as e:
            logger.error("Discovery error: %s", e)

    # ─── Summary ─────────────────────────────────────────────────────────────
    totals = {
        "run_date":        start.isoformat(),
        "sources_count":   len(sources),
        "extracted_count": sum(r["extracted"]  for r in all_results),
        "duplicates_count":sum(r["duplicates"] for r in all_results),
        "auto_imported":   sum(r["imported"]   for r in all_results),
        "pending_count":   sum(r["pending"]    for r in all_results),
        "discovery_imported": discovery_imported,
        "errors_count":    sum(r["errors"]     for r in all_results),
        "duration_seconds":round((datetime.now()-start).total_seconds(), 1),
        "source_details":  all_results,
    }

    logger.info(
        "=== Résumé: %d extraites | %d importées | %d en attente | %d découvertes | %d erreurs | %.0fs ===",
        totals["extracted_count"], totals["auto_imported"], totals["pending_count"],
        totals["discovery_imported"], totals["errors_count"], totals["duration_seconds"],
    )

    send_report(totals)
    return totals


if __name__ == "__main__":
    r = run()
    sys.exit(1 if r.get("errors_count", 0) > 5 else 0)
