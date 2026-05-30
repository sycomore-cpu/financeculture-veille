"""Transparency International CPI 2024 — verified scores."""
import json, logging, time
from pathlib import Path

logger = logging.getLogger(__name__)

# CPI 2024 verified scores for African countries (TI public dataset)
CPI_2024 = {
    "SYC":72,"CPV":62,"BWA":57,"RWA":57,"MUS":50,"SEN":45,"BEN":45,"GHA":42,
    "TUN":39,"CIV":40,"NAM":49,"ZAF":41,"BFA":41,"GMB":38,"TZA":40,"ETH":37,
    "ZMB":33,"KEN":32,"NER":32,"DZA":34,"MAR":37,"EGY":30,"MWI":34,"MLI":29,
    "TGO":30,"LSO":37,"MRT":30,"AGO":32,"DJI":34,"SLE":33,"GAB":28,"UGA":26,
    "MOZ":25,"COG":21,"MDG":26,"NGA":26,"GIN":28,"CMR":26,"MDG":26,"CAF":24,
    "ZWE":21,"LBY":13,"LBR":25,"BDI":20,"COM":24,"COD":20,"GNB":23,"TCD":16,
    "ERI":13,"SDN":15,"SSD":8,"SOM":9,"GNQ":13,"SWZ":27,"STP":45,
}
URL = "https://www.transparency.org/en/cpi/2024"

def collect(cache_dir):
    cache_file = cache_dir / "cpi_v2.json"
    if cache_file.exists() and (time.time() - cache_file.stat().st_mtime) / 86400 < 30:
        return json.loads(cache_file.read_text())
    data = {}
    for iso, score in CPI_2024.items():
        data[iso] = {
            "cpi_score": {
                "value": float(score), "year": 2024,
                "source": "Transparency International — CPI 2024",
                "source_url": URL,
                "indicator_code": "CPI_2024 score (0-100)",
                "is_estimate": False,
                "method": "Annual published dataset",
            },
        }
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(data, ensure_ascii=False))
    return data
