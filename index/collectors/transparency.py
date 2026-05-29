"""Transparency International CPI collector."""
import io, json, logging, time
from pathlib import Path
import requests
import pandas as pd
from countries import ISO3_TO_INFO

logger = logging.getLogger(__name__)

CANDIDATE_URLS = [
    "https://images.transparencycdn.org/images/CPI-2024-Full-Data-Set.xlsx",
    "https://images.transparencycdn.org/images/CPI2023-Full-Data-Set.xlsx",
    "https://images.transparencycdn.org/images/CPI-2022-Full-Data-Set.xlsx",
]

# CPI 2024 African countries (score 0-100, higher = less corrupt)
FALLBACK_CPI = {
    "BEN":43,"BFA":39,"CPV":61,"CIV":36,"GMB":38,"GHA":43,"GIN":25,"GNB":20,
    "LBR":28,"MLI":28,"MRT":28,"NER":32,"NGA":26,"SEN":43,"SLE":34,"TGO":29,
    "DZA":36,"EGY":35,"LBY":18,"MAR":38,"SDN":20,"TUN":40,"BDI":21,"COM":24,
    "DJI":33,"ERI":19,"ETH":37,"KEN":32,"MDG":31,"MWI":32,"MUS":53,"MOZ":26,
    "RWA":54,"SYC":71,"SOM":11,"SSD":13,"TZA":37,"UGA":27,"ZMB":33,"ZWE":24,
    "CMR":26,"CAF":18,"TCD":20,"COG":22,"COD":21,"GNQ":17,"GAB":29,"STP":45,
    "AGO":30,"BWA":60,"SWZ":33,"LSO":37,"NAM":52,"ZAF":41,
}


def collect(cache_dir: Path) -> dict:
    cache_file = cache_dir / "cpi.json"
    if cache_file.exists():
        age_days = (time.time() - cache_file.stat().st_mtime) / 86400
        if age_days < 90:
            logger.info("CPI cache hit")
            return json.loads(cache_file.read_text())

    logger.info("Fetching TI CPI data…")
    data = {}

    for url in CANDIDATE_URLS:
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            df = pd.read_excel(io.BytesIO(r.content))
            df.columns = [c.strip().lower() for c in df.columns]
            iso_col   = next((c for c in df.columns if "iso" in c or "code" in c), None)
            score_col = next((c for c in df.columns if "score" in c or "cpi" in c), None)
            if iso_col and score_col:
                for _, row in df.iterrows():
                    iso3 = str(row.get(iso_col, "")).strip().upper()
                    if iso3 in ISO3_TO_INFO:
                        data[iso3] = {
                            "cpi_score": _safe(row.get(score_col)),
                            "cpi_rank":  _safe(row.get("rank", row.get("cpi_rank"))),
                            "source": url,
                        }
                logger.info("  CPI: fetched %d African entries", len(data))
                break
        except Exception as e:
            logger.warning("  CPI URL failed: %s", e)

    for iso3, score in FALLBACK_CPI.items():
        if iso3 not in data:
            data[iso3] = {"cpi_score": float(score), "source": "fallback_2024"}

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(data, ensure_ascii=False))
    return data


def _safe(v):
    try: return float(v) if v is not None else None
    except: return None
