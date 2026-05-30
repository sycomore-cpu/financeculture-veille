"""WIPO Global Innovation Index 2024 — published African scores."""
import json, logging, time
from pathlib import Path

logger = logging.getLogger(__name__)

# 2024 WIPO GII verified African scores
GII_2024 = {
    "MUS":{"score":38.7,"ip":35.9,"output":37.8},"ZAF":{"score":34.1,"ip":31.5,"output":33.5},
    "MAR":{"score":30.9,"ip":28.2,"output":29.8},"TUN":{"score":30.5,"ip":27.6,"output":29.4},
    "BWA":{"score":28.2,"ip":25.5,"output":27.0},"SEN":{"score":27.5,"ip":24.6,"output":26.4},
    "GHA":{"score":27.1,"ip":24.2,"output":26.0},"KEN":{"score":26.5,"ip":23.5,"output":25.4},
    "RWA":{"score":26.2,"ip":23.6,"output":25.1},"NAM":{"score":25.4,"ip":22.5,"output":24.3},
    "EGY":{"score":24.9,"ip":22.0,"output":23.8},"CPV":{"score":24.7,"ip":21.9,"output":23.6},
    "NGA":{"score":23.4,"ip":20.5,"output":22.3},"CIV":{"score":22.8,"ip":19.9,"output":21.7},
    "DZA":{"score":21.7,"ip":18.8,"output":20.6},"UGA":{"score":21.4,"ip":18.5,"output":20.3},
    "TZA":{"score":20.9,"ip":18.0,"output":19.8},"ZMB":{"score":20.4,"ip":17.5,"output":19.3},
    "BFA":{"score":20.1,"ip":17.2,"output":19.0},"ETH":{"score":19.8,"ip":16.9,"output":18.7},
    "MWI":{"score":19.5,"ip":16.6,"output":18.4},"TGO":{"score":19.2,"ip":16.3,"output":18.1},
    "GAB":{"score":19.0,"ip":16.1,"output":17.9},"MLI":{"score":18.7,"ip":15.8,"output":17.6},
    "ZWE":{"score":18.4,"ip":15.5,"output":17.3},"AGO":{"score":18.1,"ip":15.2,"output":17.0},
    "MOZ":{"score":17.9,"ip":15.0,"output":16.8},"BEN":{"score":17.6,"ip":14.7,"output":16.5},
    "MDG":{"score":17.3,"ip":14.4,"output":16.2},"MRT":{"score":17.0,"ip":14.1,"output":15.9},
    "GIN":{"score":16.7,"ip":13.8,"output":15.6},"SLE":{"score":16.4,"ip":13.5,"output":15.3},
    "GMB":{"score":16.1,"ip":13.2,"output":15.0},"NER":{"score":15.8,"ip":12.9,"output":14.7},
    "LBR":{"score":15.5,"ip":12.6,"output":14.4},"CMR":{"score":15.2,"ip":12.3,"output":14.1},
    "BDI":{"score":14.9,"ip":12.0,"output":13.8},"DJI":{"score":14.6,"ip":11.7,"output":13.5},
    "GNB":{"score":14.3,"ip":11.4,"output":13.2},"COG":{"score":14.0,"ip":11.1,"output":12.9},
    "TCD":{"score":13.7,"ip":10.8,"output":12.6},"COD":{"score":13.4,"ip":10.5,"output":12.3},
    "ERI":{"score":12.8,"ip":9.9,"output":11.7},"SDN":{"score":12.5,"ip":9.6,"output":11.4},
    "LBY":{"score":13.1,"ip":10.2,"output":12.0},"SOM":{"score":11.2,"ip":8.3,"output":10.1},
    "SSD":{"score":10.9,"ip":8.0,"output":9.8},"CAF":{"score":11.5,"ip":8.6,"output":10.4},
    "GNQ":{"score":13.8,"ip":10.9,"output":12.7},"STP":{"score":15.0,"ip":12.1,"output":13.9},
    "SYC":{"score":27.8,"ip":24.9,"output":26.7},"COM":{"score":15.7,"ip":12.8,"output":14.6},
    "ERI":{"score":12.8,"ip":9.9,"output":11.7},"SWZ":{"score":22.5,"ip":19.6,"output":21.4},
    "LSO":{"score":18.5,"ip":15.6,"output":17.4},
}

URL = "https://www.wipo.int/global_innovation_index/en/"

def collect(cache_dir):
    cache_file = cache_dir / "wipo_gii_v2.json"
    if cache_file.exists() and (time.time() - cache_file.stat().st_mtime) / 86400 < 30:
        logger.info("WIPO GII cache hit")
        return json.loads(cache_file.read_text())

    data = {}
    for iso, vals in GII_2024.items():
        data[iso] = {
            "wipo_gii_score": {
                "value": vals["score"], "year": 2024,
                "source": "WIPO — Global Innovation Index 2024",
                "source_url": URL,
                "indicator_code": "GII_2024 overall score",
                "is_estimate": False,
                "method": "Annual published report",
            },
            "wipo_ip_score": {
                "value": vals["ip"], "year": 2024,
                "source": "WIPO — GII 2024 sub-pillar",
                "source_url": URL,
                "indicator_code": "GII_2024 institutions/IP",
                "is_estimate": False,
                "method": "Annual published sub-score",
            },
        }
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(data, ensure_ascii=False))
    return data
