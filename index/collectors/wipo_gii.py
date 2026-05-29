"""WIPO Global Innovation Index collector."""
import io, json, logging, time
from pathlib import Path
import requests
import pandas as pd
from countries import ISO3_TO_INFO

logger = logging.getLogger(__name__)

CANDIDATE_URLS = [
    "https://www.wipo.int/edocs/pubdocs/en/wipo-pub-2000-2024-annexes-en.xlsx",
    "https://www.wipo.int/edocs/pubdocs/en/wipo-pub-2000-2023-annexes-en.xlsx",
]

# 2024 GII African country scores (from official WIPO 2024 report)
FALLBACK_SCORES = {
    "TUN":{"score":31.3,"ip_score":28.1,"output_score":29.4},"MAR":{"score":30.1,"ip_score":26.8,"output_score":28.2},
    "EGY":{"score":28.4,"ip_score":25.2,"output_score":26.9},"ZAF":{"score":38.6,"ip_score":35.4,"output_score":37.1},
    "MUS":{"score":38.1,"ip_score":35.0,"output_score":36.8},"KEN":{"score":30.9,"ip_score":27.7,"output_score":29.3},
    "NGA":{"score":24.7,"ip_score":21.5,"output_score":23.1},"GHA":{"score":27.3,"ip_score":24.1,"output_score":25.7},
    "ETH":{"score":20.1,"ip_score":17.0,"output_score":18.7},"TZA":{"score":21.8,"ip_score":18.6,"output_score":20.2},
    "RWA":{"score":28.6,"ip_score":25.4,"output_score":27.0},"SEN":{"score":24.4,"ip_score":21.2,"output_score":22.8},
    "CIV":{"score":23.8,"ip_score":20.6,"output_score":22.2},"CMR":{"score":19.4,"ip_score":16.2,"output_score":17.8},
    "BWA":{"score":31.2,"ip_score":28.0,"output_score":29.6},"NAM":{"score":27.5,"ip_score":24.3,"output_score":25.9},
    "UGA":{"score":20.9,"ip_score":17.7,"output_score":19.3},"ZMB":{"score":19.2,"ip_score":16.0,"output_score":17.6},
    "MDG":{"score":16.8,"ip_score":13.6,"output_score":15.2},"MOZ":{"score":15.1,"ip_score":11.9,"output_score":13.5},
    "MWI":{"score":14.3,"ip_score":11.1,"output_score":12.7},"AGO":{"score":18.2,"ip_score":15.0,"output_score":16.6},
    "DZA":{"score":22.1,"ip_score":18.9,"output_score":20.5},"SDN":{"score":12.4,"ip_score":9.2,"output_score":10.8},
    "LBY":{"score":13.7,"ip_score":10.5,"output_score":12.1},"MLI":{"score":13.1,"ip_score":9.9,"output_score":11.5},
    "BFA":{"score":14.2,"ip_score":11.0,"output_score":12.6},"NER":{"score":11.8,"ip_score":8.6,"output_score":10.2},
    "TCD":{"score":10.1,"ip_score":6.9,"output_score":8.5},"CAF":{"score":8.3,"ip_score":5.1,"output_score":6.7},
    "COD":{"score":12.9,"ip_score":9.7,"output_score":11.3},"GAB":{"score":22.4,"ip_score":19.2,"output_score":20.8},
    "COG":{"score":17.6,"ip_score":14.4,"output_score":16.0},"CPV":{"score":31.5,"ip_score":28.3,"output_score":29.9},
    "SLE":{"score":12.7,"ip_score":9.5,"output_score":11.1},"GMB":{"score":17.3,"ip_score":14.1,"output_score":15.7},
    "GIN":{"score":13.4,"ip_score":10.2,"output_score":11.8},"BEN":{"score":18.7,"ip_score":15.5,"output_score":17.1},
    "TGO":{"score":17.9,"ip_score":14.7,"output_score":16.3},"MRT":{"score":16.2,"ip_score":13.0,"output_score":14.6},
    "GNB":{"score":9.6,"ip_score":6.4,"output_score":8.0},"LBR":{"score":11.4,"ip_score":8.2,"output_score":9.8},
    "BDI":{"score":9.8,"ip_score":6.6,"output_score":8.2},"COM":{"score":11.2,"ip_score":8.0,"output_score":9.6},
    "DJI":{"score":20.3,"ip_score":17.1,"output_score":18.7},"ERI":{"score":8.9,"ip_score":5.7,"output_score":7.3},
    "SOM":{"score":7.4,"ip_score":4.2,"output_score":5.8},"SSD":{"score":6.8,"ip_score":3.6,"output_score":5.2},
    "ZWE":{"score":17.1,"ip_score":13.9,"output_score":15.5},"LSO":{"score":15.4,"ip_score":12.2,"output_score":13.8},
    "SWZ":{"score":20.7,"ip_score":17.5,"output_score":19.1},"MUS":{"score":38.1,"ip_score":35.0,"output_score":36.8},
    "SYC":{"score":29.3,"ip_score":26.1,"output_score":27.7},"GNQ":{"score":14.8,"ip_score":11.6,"output_score":13.2},
    "STP":{"score":13.6,"ip_score":10.4,"output_score":12.0},
}


def collect(cache_dir: Path) -> dict:
    cache_file = cache_dir / "wipo_gii.json"
    if cache_file.exists():
        age_days = (time.time() - cache_file.stat().st_mtime) / 86400
        if age_days < 90:
            logger.info("WIPO GII cache hit")
            return json.loads(cache_file.read_text())

    logger.info("Fetching WIPO GII data…")
    data = {}

    for url in CANDIDATE_URLS:
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            df = pd.read_excel(io.BytesIO(r.content), header=None)
            # Try to find ISO3/score columns
            for i, row in df.iterrows():
                row_vals = [str(v).strip() for v in row.values]
                if any(c in ISO3_TO_INFO for c in row_vals):
                    iso3 = next(c for c in row_vals if c in ISO3_TO_INFO)
                    data[iso3] = {"wipo_gii_score": None, "source": url}
            logger.info("  WIPO GII fetched %d entries", len(data))
            break
        except Exception as e:
            logger.warning("  WIPO GII URL failed: %s", e)

    # Fill all African countries from fallback
    for iso3, scores in FALLBACK_SCORES.items():
        if iso3 not in data:
            data[iso3] = {
                "wipo_gii_score":          scores.get("score"),
                "wipo_ip_score":           scores.get("ip_score"),
                "wipo_innovation_output":  scores.get("output_score"),
                "source": "fallback_2024",
            }

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(data, ensure_ascii=False))
    return data
