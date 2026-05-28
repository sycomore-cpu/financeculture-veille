"""
Finance Culture — Veille Opportunités
Orchestrateur: scrape → enrich → deduplicate → import → report
Runs Mon & Thu via GitHub Actions.
"""
import logging
import sys
from pathlib import Path
from datetime import datetime
import yaml

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("veille")

sys.path.insert(0, str(Path(__file__).parent))
from scraper       import scrape_source
from enricher      import enrich
from deduplicator  import filter_new
from importer      import get_existing_opportunities, import_batch
from reporter      import send_report

SOURCES_DIR = Path(__file__).parent.parent / "sources"
AUTO_IMPORT_THRESHOLD = 90


def load_sources() -> list:
    sources = []
    for path in sorted(SOURCES_DIR.glob("*.yaml")):
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f)
            if data and "sources" in data:
                sources.extend(data["sources"])
        except Exception as e:
            logger.warning(f"Failed to load {path}: {e}")
    logger.info(f"Loaded {len(sources)} sources")
    return sources


def run() -> dict:
    logger.info("=== FC Veille — Démarrage ===")
    start = datetime.now()
    results = {
        "run_date": start.isoformat(),
        "sources_count": 0, "raw_count": 0, "enriched_count": 0,
        "duplicates_count": 0, "auto_imported": 0, "pending_count": 0,
        "errors_count": 0, "new_opps": [], "duplicate_opps": [],
    }

    sources = [s for s in load_sources() if s.get("actif", True)]
    results["sources_count"] = len(sources)
    if not sources:
        logger.warning("No active sources found.")
        return results

    existing_opps = get_existing_opportunities()
    logger.info(f"{len(existing_opps)} existing opportunities in DB")

    all_raw = []
    for source in sources:
        try:
            logger.info(f"Scraping: {source.get('name', source.get('url','?'))}")
            all_raw.extend(scrape_source(source))
        except Exception as e:
            logger.error(f"Scrape error {source.get('url','?')}: {e}")
            results["errors_count"] += 1

    results["raw_count"] = len(all_raw)

    enriched = []
    for raw in all_raw:
        try:
            e = enrich(raw)
            if e.get("titre") and len(e["titre"]) > 10:
                enriched.append(e)
        except Exception as e:
            results["errors_count"] += 1

    results["enriched_count"] = len(enriched)
    logger.info(f"Enriched: {len(enriched)}")

    new_opps, dup_opps = filter_new(enriched, existing_opps)
    results["duplicates_count"] = len(dup_opps)
    results["duplicate_opps"]   = dup_opps
    results["new_opps"]         = new_opps
    logger.info(f"New: {len(new_opps)}, Duplicates: {len(dup_opps)}")

    auto   = [o for o in new_opps if o.get("confidence_score",0) >= AUTO_IMPORT_THRESHOLD]
    pending = [o for o in new_opps if o.get("confidence_score",0) < AUTO_IMPORT_THRESHOLD]

    if auto:
        ir = import_batch(auto)
        results["auto_imported"] = len(ir.get("imported", []))
        results["errors_count"] += len(ir.get("failed", []))
        logger.info(f"Auto-imported: {results['auto_imported']}")

    if pending:
        for o in pending:
            o["statut"] = "pending"
        ir = import_batch(pending)
        results["pending_count"] = len(ir.get("imported", []))
        logger.info(f"Pending queued: {results['pending_count']}")

    results["duration_seconds"] = round((datetime.now()-start).total_seconds(), 1)
    logger.info(f"=== Done in {results['duration_seconds']}s ===")
    send_report(results)
    return results


if __name__ == "__main__":
    r = run()
    sys.exit(1 if r.get("errors_count", 0) > 10 else 0)
