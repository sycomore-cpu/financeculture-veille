"""CSV + JSON output generation with full source metadata per indicator."""
import csv, json, logging
from datetime import datetime
from pathlib import Path
from countries import COUNTRIES, ISO3_TO_INFO
from sources_registry import get_source

logger = logging.getLogger(__name__)


def quarter_label() -> str:
    now = datetime.utcnow()
    return f"{now.year}-Q{(now.month - 1) // 3 + 1}"


def write_raw_csv(raw: dict, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    sample = next(iter(raw.values()))
    fields = ["iso3", "country", "subregion"] + sorted(sample.keys())

    with (out_dir / "financeculture_raw_data.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(fields)
        for iso in raw:
            info = ISO3_TO_INFO.get(iso, {})
            row = [iso, info.get("name", ""), info.get("subregion", "")] + \
                  [raw[iso].get(field, "") for field in fields[3:]]
            w.writerow(row)


def write_dimensions_csv(dims: dict, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "financeculture_dimensions.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso3", "country", "subregion",
                    "x_fin", "x_dig", "x_ai", "x_gov", "x_mkt",
                    "R", "fragility", "resilience_score", "rank_africa"])
        for iso, d in sorted(dims.items(), key=lambda x: x[1].get("rank_africa") or 999):
            info = ISO3_TO_INFO.get(iso, {})
            w.writerow([iso, info.get("name", ""), info.get("subregion", ""),
                        d.get("x_fin"), d.get("x_dig"), d.get("x_ai"),
                        d.get("x_gov"), d.get("x_mkt"),
                        d.get("R"), d.get("fragility"),
                        d.get("resilience_score"), d.get("rank_africa")])


def write_quality_csv(raw: dict, flags: dict, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "financeculture_data_quality_report.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso3", "country", "indicator", "status", "year",
                    "value", "source", "source_url", "estimation_method"])
        for iso, fields in flags.items():
            info = ISO3_TO_INFO.get(iso, {})
            for field, status in fields.items():
                year = raw.get(iso, {}).get(f"{field}_year", "")
                val  = raw.get(iso, {}).get(field, "")
                src  = get_source(field)
                w.writerow([iso, info.get("name", ""), field, status, year, val,
                            src["source"], src["url"], src["method"]])


def write_json(dims: dict, raw: dict, flags: dict, out_dir: Path):
    """Generate the main JSON output with full source provenance per indicator."""
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = []
    for iso, d in sorted(dims.items(), key=lambda x: x[1].get("rank_africa") or 999):
        info = ISO3_TO_INFO.get(iso, {})

        statuses = list(flags.get(iso, {}).values())
        exact_count = sum(1 for s in statuses if s == "exact")
        ratio = exact_count / max(len(statuses), 1)
        if   ratio >= 0.85: quality = "high"
        elif ratio >= 0.60: quality = "medium"
        elif ratio >= 0.30: quality = "low"
        else:               quality = "very_low"

        # Build enriched indicator objects (value + source + year + status)
        indicators = {}
        for k, v in raw.get(iso, {}).items():
            if k.endswith("_year") or k.endswith("_flag"):
                continue
            src     = get_source(k)
            year    = raw.get(iso, {}).get(f"{k}_year")
            fl      = flags.get(iso, {}).get(k, raw.get(iso, {}).get(f"{k}_flag", "unknown"))
            indicators[k] = {
                "value":       v,
                "year":        year,
                "status":      fl,
                "label":       src["label_fr"],
                "source":      src["source"],
                "source_url":  src["url"],
                "method":      src["method"],
                "type":        src["type"],
            }

        payload.append({
            "iso3":             iso,
            "country":          info.get("name", ""),
            "country_fr":       info.get("name_fr", info.get("name", "")),
            "region":           info.get("subregion", ""),
            "resilience_score": d.get("resilience_score"),
            "rank_africa":      d.get("rank_africa"),
            "fragility":        d.get("fragility"),
            "dimensions": {
                "x_fin": d.get("x_fin"),
                "x_dig": d.get("x_dig"),
                "x_ai":  d.get("x_ai"),
                "x_gov": d.get("x_gov"),
                "x_mkt": d.get("x_mkt"),
            },
            "indicators":   indicators,
            "data_quality": quality,
            "last_updated": quarter_label(),
        })

    (out_dir / "financeculture_index.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2)
    )

    # Sidecar: sources registry — useful for the public page
    from sources_registry import SOURCES
    (out_dir / "financeculture_sources.json").write_text(
        json.dumps(SOURCES, ensure_ascii=False, indent=2)
    )
