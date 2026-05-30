#!/usr/bin/env python3
"""FinanceCulture Index Builder v2 — traceable, no subjective proxies."""
import csv, logging, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from collectors import world_bank, oxford_ai, wipo_gii, transparency, unctad
from processors.calculator import compute_all
from outputs.generator import (
    write_dimensions_csv, write_raw_csv, write_quality_csv, write_json, write_xlsx
)
from countries import COUNTRIES, ISO3_SET

ROOT   = Path(__file__).parent
CACHE  = ROOT / "cache"
OUTPUT = ROOT / "output"
STATIC = ROOT / "static_data.csv"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("index")


def load_static():
    """Curated binary/qualitative indicators."""
    static = {}
    if not STATIC.exists(): return static
    with STATIC.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            iso = row.get("iso3", "").strip()
            if iso in ISO3_SET:
                static[iso] = {}
                for fname in ["has_national_icc_fund", "has_culture_ministry",
                              "ratified_unesco_2005", "has_collective_management_society"]:
                    try:
                        v = float(row.get(fname, "0") or 0)
                    except (ValueError, TypeError):
                        v = 0
                    static[iso][fname] = {
                        "value": v, "year": 2025,
                        "source": "Curation FinanceCulture",
                        "source_url": "https://financeculture.fr/admin/index-resilience",
                        "indicator_code": fname,
                        "is_estimate": False,
                        "method": "Vérification sites officiels ministères + UNESCO + CISAC",
                    }
    return static


def merge(raw, src):
    for iso, fields in src.items():
        if iso not in raw: raw[iso] = {}
        for k, v in fields.items():
            raw[iso][k] = v


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    logger.info("═══════════════════════════════════════════════")
    logger.info("FinanceCulture Index Builder v2 — Dombou et al. 2025")
    logger.info("═══════════════════════════════════════════════")

    raw = {c["iso3"]: {} for c in COUNTRIES}
    logger.info("Step 1 — Collect")
    merge(raw, world_bank.collect(CACHE))
    merge(raw, oxford_ai.collect(CACHE))
    merge(raw, wipo_gii.collect(CACHE))
    merge(raw, transparency.collect(CACHE))
    merge(raw, unctad.collect(CACHE))
    merge(raw, load_static())

    logger.info("Step 2 — Compute R")
    dims, flags, raw_enriched, norm_fields = compute_all(raw)

    logger.info("Step 3 — Output")
    write_dimensions_csv(dims, OUTPUT)
    write_raw_csv(raw_enriched, OUTPUT)
    write_quality_csv(raw_enriched, flags, OUTPUT)
    write_json(dims, raw_enriched, flags, OUTPUT)
    write_xlsx(dims, raw_enriched, flags, norm_fields, OUTPUT)

    logger.info("Step 4 — Summary")
    top10 = sorted(dims.items(), key=lambda x: x[1]["rank_africa"])[:10]
    for iso, d in top10:
        logger.info("  #%d %s — score %.1f (x_mkt=%.2f x_gov=%.2f)",
                    d["rank_africa"], iso, d["resilience_score"], d["x_mkt"], d["x_gov"])
    logger.info("✓ Done — outputs in %s", OUTPUT)


if __name__ == "__main__":
    main()
