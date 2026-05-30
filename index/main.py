#!/usr/bin/env python3
"""
FinanceCulture Index — Orchestrator
Computes the African ICC Financial Resilience Index from public data sources.

Model: R = x_fin^0.25 * x_dig^0.25 * (x_ai * x_gov)^0.25 * x_mkt^0.25
Reference: Dombou et al. (2025), BOHR Int. J. Finance and Market Research.
"""
import csv, logging, os, sys
from pathlib import Path

# Ensure module discovery
sys.path.insert(0, str(Path(__file__).parent))

from collectors import world_bank, oxford_ai, wipo_gii, transparency, unctad
from processors.calculator import compute_all
from outputs.generator import (
    write_raw_csv, write_dimensions_csv, write_quality_csv, write_json
)
from countries import COUNTRIES, ISO3_SET

ROOT   = Path(__file__).parent
CACHE  = ROOT / "cache"
OUTPUT = ROOT / "output"
STATIC = ROOT / "static_data.csv"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(OUTPUT / "errors.log", mode="a"),
    ] if OUTPUT.exists() else [logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("index")


def load_static() -> dict:
    """Load the manually-curated binary indicators CSV."""
    static = {}
    if not STATIC.exists():
        logger.warning("static_data.csv not found")
        return static
    with STATIC.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            iso = row.get("iso3", "").strip()
            if iso in ISO3_SET:
                static[iso] = {
                    "has_national_icc_fund":             _i(row.get("has_national_icc_fund")),
                    "has_culture_ministry":              _i(row.get("has_culture_ministry")),
                    "ratified_unesco_2005":              _i(row.get("ratified_unesco_2005")),
                    "has_collective_management_society": _i(row.get("has_collective_management_society")),
                    "oif_member":                        _i(row.get("oif_member")),
                    "n_international_festivals":         _i(row.get("n_international_festivals")),
                    "n_public_icc_programs_score":       _i(row.get("n_public_icc_programs_score")),
                    "afrihubs_count":                    _i(row.get("afrihubs_count")),
                }
    return static


def _i(v):
    try: return float(v) if v not in (None, "") else None
    except: return None


def load_fc_opportunities() -> dict:
    """
    Fetch opportunity counts per country from FinanceCulture API.
    Falls back to a per-country count derived from FC_OPP_COUNTS env var (JSON).
    """
    import json, requests
    counts = {iso: 0 for iso in ISO3_SET}

    env_counts = os.environ.get("FC_OPP_COUNTS")
    if env_counts:
        try:
            data = json.loads(env_counts)
            for iso, n in data.items():
                if iso in counts:
                    counts[iso] = int(n)
            return counts
        except Exception as e:
            logger.warning("FC_OPP_COUNTS env JSON invalid: %s", e)

    api_url = os.environ.get("FC_API_URL", "").rstrip("/")
    api_key = os.environ.get("FC_API_KEY", "")
    if api_url and api_key:
        try:
            r = requests.get(
                f"{api_url}/api/opportunites/sync",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=15,
            )
            if r.ok:
                for opp in r.json().get("data", []):
                    pays = opp.get("pays_eligibles") or []
                    if isinstance(pays, str):
                        pays = [pays]
                    for p in pays:
                        # crude name → ISO3 mapping
                        p_clean = (p or "").strip().lower()
                        for c in COUNTRIES:
                            if c["name"].lower() in p_clean or c["name_fr"].lower() in p_clean:
                                counts[c["iso3"]] += 1
        except Exception as e:
            logger.warning("FC API fetch failed: %s", e)
    return counts


def merge_into_raw(raw: dict, source_data: dict):
    """Merge nested source data into the raw aggregation dict."""
    for iso, fields in source_data.items():
        if iso not in raw:
            raw[iso] = {}
        for k, v in fields.items():
            if k != "source":
                raw[iso][k] = v


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)

    logger.info("══════════════════════════════════════════════")
    logger.info("FinanceCulture Index Builder — Dombou et al. (2025)")
    logger.info("══════════════════════════════════════════════")

    raw = {c["iso3"]: {} for c in COUNTRIES}

    # ── Step 1: Collect data ──────────────────────────────────────────────
    logger.info("Step 1/4 — Collecting data…")
    merge_into_raw(raw, world_bank.collect(CACHE))
    merge_into_raw(raw, oxford_ai.collect(CACHE))
    merge_into_raw(raw, wipo_gii.collect(CACHE))
    merge_into_raw(raw, transparency.collect(CACHE))
    merge_into_raw(raw, unctad.collect(CACHE))
    merge_into_raw(raw, load_static())

    # Pull FC opportunities per country
    fc_counts = load_fc_opportunities()
    logger.info("FC opportunities: %d total across %d countries",
                sum(fc_counts.values()), sum(1 for v in fc_counts.values() if v > 0))

    # ── Step 2: Compute dimensions + R ────────────────────────────────────
    logger.info("Step 2/4 — Computing dimensions and R…")
    dims, flags = compute_all(raw, fc_counts)

    # ── Step 3: Write outputs ─────────────────────────────────────────────
    logger.info("Step 3/4 — Writing outputs to %s …", OUTPUT)
    write_raw_csv(raw, OUTPUT)
    write_dimensions_csv(dims, OUTPUT)
    write_quality_csv(raw, flags, OUTPUT)
    write_json(dims, raw, flags, OUTPUT)

    # ── Step 4: Summary ───────────────────────────────────────────────────
    logger.info("Step 4/4 — Summary")
    top5 = sorted(dims.items(), key=lambda x: x[1].get("rank_africa") or 999)[:5]
    for iso, d in top5:
        logger.info("  #%d %s — resilience %.1f",
                    d.get("rank_africa"), iso, d.get("resilience_score") or 0)
    logger.info("✓ Done. Outputs in %s", OUTPUT)


if __name__ == "__main__":
    main()
