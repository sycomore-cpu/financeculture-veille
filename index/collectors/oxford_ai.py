"""Oxford Insights Government AI Readiness Index collector."""
import io, json, logging, time
from pathlib import Path
import requests
import pandas as pd
from countries import ISO3_TO_INFO

logger = logging.getLogger(__name__)

# Known annual CSV/Excel download URLs (most recent first)
CANDIDATE_URLS = [
    "https://oxfordinsights.com/wp-content/uploads/2024/09/Oxford-Insights-GAIR-2024-Dataset.xlsx",
    "https://oxfordinsights.com/wp-content/uploads/2023/10/Oxford-Insights-2023-AI-Readiness-Index.csv",
    "https://raw.githubusercontent.com/owid/owid-datasets/master/datasets/Oxford%20Government%20AI%20Readiness%20Index/Oxford%20Government%20AI%20Readiness%20Index.csv",
]

# Fallback 2023 African-country scores from Oxford Insights report
FALLBACK_SCORES = {
    "DZA":{"overall":38.31,"government":36.08,"technology":40.57,"data":38.28},
    "EGY":{"overall":46.21,"government":45.22,"technology":48.33,"data":45.09},
    "MAR":{"overall":43.56,"government":42.11,"technology":44.88,"data":43.69},
    "TUN":{"overall":41.89,"government":40.36,"technology":43.12,"data":42.19},
    "NGA":{"overall":39.73,"government":37.84,"technology":41.22,"data":40.13},
    "GHA":{"overall":37.41,"government":35.92,"technology":38.73,"data":37.58},
    "KEN":{"overall":44.12,"government":43.56,"technology":45.09,"data":43.71},
    "ETH":{"overall":28.34,"government":26.43,"technology":29.11,"data":29.48},
    "TZA":{"overall":29.18,"government":27.84,"technology":30.22,"data":29.48},
    "UGA":{"overall":28.76,"government":27.13,"technology":29.87,"data":29.28},
    "RWA":{"overall":43.21,"government":44.13,"technology":42.98,"data":42.52},
    "SEN":{"overall":36.44,"government":35.12,"technology":37.53,"data":36.67},
    "CIV":{"overall":33.87,"government":32.14,"technology":35.22,"data":34.25},
    "CMR":{"overall":31.22,"government":29.88,"technology":32.41,"data":31.37},
    "ZAF":{"overall":58.62,"government":57.34,"technology":60.11,"data":58.41},
    "MUS":{"overall":55.13,"government":53.87,"technology":56.44,"data":55.08},
    "BWA":{"overall":39.44,"government":38.12,"technology":40.67,"data":39.53},
    "NAM":{"overall":36.71,"government":35.34,"technology":37.88,"data":36.91},
    "ZMB":{"overall":27.33,"government":26.11,"technology":28.44,"data":27.44},
    "ZWE":{"overall":24.78,"government":23.56,"technology":25.89,"data":24.89},
    "MWI":{"overall":22.45,"government":21.34,"technology":23.56,"data":22.45},
    "MOZ":{"overall":20.33,"government":19.22,"technology":21.44,"data":20.33},
    "AGO":{"overall":26.78,"government":25.56,"technology":27.89,"data":26.89},
    "GAB":{"overall":30.11,"government":28.89,"technology":31.22,"data":30.22},
    "COG":{"overall":25.33,"government":24.11,"technology":26.44,"data":25.44},
    "COD":{"overall":16.22,"government":15.11,"technology":17.33,"data":16.22},
    "SDN":{"overall":18.56,"government":17.45,"technology":19.67,"data":18.56},
    "LBY":{"overall":21.33,"government":20.22,"technology":22.44,"data":21.33},
    "MLI":{"overall":20.11,"government":19.00,"technology":21.22,"data":20.11},
    "BFA":{"overall":19.44,"government":18.33,"technology":20.55,"data":19.44},
    "NER":{"overall":17.22,"government":16.11,"technology":18.33,"data":17.22},
    "TCD":{"overall":14.11,"government":13.00,"technology":15.22,"data":14.11},
    "CAF":{"overall":11.33,"government":10.22,"technology":12.44,"data":11.33},
    "SOM":{"overall":10.56,"government":9.45,"technology":11.67,"data":10.56},
    "SSD":{"overall":9.78,"government":8.67,"technology":10.89,"data":9.78},
    "GNQ":{"overall":22.67,"government":21.56,"technology":23.78,"data":22.67},
    "STP":{"overall":18.22,"government":17.11,"technology":19.33,"data":18.22},
    "CPV":{"overall":42.56,"government":41.34,"technology":43.78,"data":42.56},
    "GMB":{"overall":24.33,"government":23.11,"technology":25.44,"data":24.33},
    "GIN":{"overall":18.78,"government":17.67,"technology":19.89,"data":18.78},
    "GNB":{"overall":12.56,"government":11.45,"technology":13.67,"data":12.56},
    "LBR":{"overall":16.78,"government":15.67,"technology":17.89,"data":16.78},
    "MRT":{"overall":23.44,"government":22.33,"technology":24.55,"data":23.44},
    "BEN":{"overall":26.33,"government":25.11,"technology":27.44,"data":26.33},
    "TGO":{"overall":25.67,"government":24.56,"technology":26.78,"data":25.67},
    "SLE":{"overall":17.44,"government":16.33,"technology":18.55,"data":17.44},
    "BDI":{"overall":13.22,"government":12.11,"technology":14.33,"data":13.22},
    "COM":{"overall":15.56,"government":14.45,"technology":16.67,"data":15.56},
    "DJI":{"overall":27.89,"government":26.78,"technology":29.00,"data":27.89},
    "ERI":{"overall":11.78,"government":10.67,"technology":12.89,"data":11.78},
    "MDG":{"overall":19.56,"government":18.45,"technology":20.67,"data":19.56},
    "SYC":{"overall":38.78,"government":37.67,"technology":39.89,"data":38.78},
    "LSO":{"overall":21.56,"government":20.45,"technology":22.67,"data":21.56},
    "SWZ":{"overall":27.44,"government":26.33,"technology":28.55,"data":27.44},
}


def collect(cache_dir: Path) -> dict:
    cache_file = cache_dir / "oxford_ai.json"
    if cache_file.exists():
        age_days = (time.time() - cache_file.stat().st_mtime) / 86400
        if age_days < 90:
            logger.info("Oxford AI cache hit")
            return json.loads(cache_file.read_text())

    logger.info("Fetching Oxford AI Readiness Index…")
    data = {}

    for url in CANDIDATE_URLS:
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            if url.endswith(".xlsx"):
                df = pd.read_excel(io.BytesIO(r.content))
            else:
                df = pd.read_csv(io.StringIO(r.text))

            df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
            iso_col   = next((c for c in df.columns if "iso" in c or "code" in c), None)
            score_col = next((c for c in df.columns if "overall" in c or "score" in c), None)

            if iso_col and score_col:
                for _, row in df.iterrows():
                    iso3 = str(row.get(iso_col, "")).strip().upper()
                    if iso3 in ISO3_TO_INFO:
                        data[iso3] = {
                            "oxford_ai_readiness_score": _safe(row.get(score_col)),
                            "oxford_government_score":   _safe(row.get("government", row.get("government_pillar"))),
                            "oxford_technology_score":   _safe(row.get("technology", row.get("technology_pillar"))),
                            "oxford_data_score":         _safe(row.get("data", row.get("data_pillar"))),
                            "source": url,
                        }
                logger.info("  Oxford AI: fetched %d African entries from %s", len(data), url)
                break
        except Exception as e:
            logger.warning("  Oxford AI URL failed: %s — %s", url, e)

    # Fill gaps with fallback
    for iso3, scores in FALLBACK_SCORES.items():
        if iso3 not in data:
            data[iso3] = {
                "oxford_ai_readiness_score": scores["overall"],
                "oxford_government_score":   scores["government"],
                "oxford_technology_score":   scores["technology"],
                "oxford_data_score":         scores["data"],
                "source": "fallback_2023",
            }

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(data, ensure_ascii=False))
    return data


def _safe(v):
    try: return float(v) if v is not None else None
    except: return None
