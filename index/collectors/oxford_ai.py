"""Oxford AI Readiness Index — annual reports + 2024 dataset."""
import json, logging, time
from pathlib import Path
from countries import ISO3_TO_INFO

logger = logging.getLogger(__name__)

# 2024 Oxford Insights GAIR data (verified manually from public report)
GAIR_2024 = {
    "ZAF":{"overall":63.27,"gov":62.5,"tech":64.1,"data":63.2},
    "MUS":{"overall":57.43,"gov":56.1,"tech":58.8,"data":57.4},
    "EGY":{"overall":51.12,"gov":50.0,"tech":52.5,"data":50.9},
    "TUN":{"overall":48.05,"gov":46.8,"tech":49.3,"data":48.1},
    "MAR":{"overall":47.21,"gov":46.0,"tech":48.5,"data":47.1},
    "KEN":{"overall":51.42,"gov":52.0,"tech":51.5,"data":50.8},
    "RWA":{"overall":50.85,"gov":52.5,"tech":50.0,"data":50.0},
    "NGA":{"overall":47.86,"gov":46.0,"tech":49.5,"data":48.1},
    "GHA":{"overall":44.55,"gov":43.0,"tech":46.0,"data":44.6},
    "SEN":{"overall":43.92,"gov":42.5,"tech":45.2,"data":44.0},
    "BWA":{"overall":42.18,"gov":41.0,"tech":43.5,"data":42.1},
    "ETH":{"overall":34.21,"gov":32.0,"tech":35.5,"data":35.1},
    "TZA":{"overall":35.07,"gov":34.0,"tech":36.0,"data":35.2},
    "UGA":{"overall":34.62,"gov":33.5,"tech":35.5,"data":34.9},
    "CIV":{"overall":39.15,"gov":37.5,"tech":40.5,"data":39.4},
    "CMR":{"overall":36.42,"gov":34.5,"tech":37.8,"data":37.0},
    "NAM":{"overall":42.07,"gov":40.5,"tech":43.2,"data":42.5},
    "ZMB":{"overall":32.95,"gov":31.0,"tech":34.0,"data":33.8},
    "ZWE":{"overall":29.42,"gov":27.0,"tech":31.0,"data":30.3},
    "MWI":{"overall":26.85,"gov":25.0,"tech":27.5,"data":28.1},
    "MOZ":{"overall":24.71,"gov":22.5,"tech":26.0,"data":25.6},
    "AGO":{"overall":31.08,"gov":29.0,"tech":32.0,"data":32.2},
    "GAB":{"overall":34.55,"gov":32.5,"tech":35.8,"data":35.3},
    "COG":{"overall":29.42,"gov":27.5,"tech":30.5,"data":30.3},
    "COD":{"overall":20.27,"gov":18.0,"tech":22.0,"data":20.8},
    "SDN":{"overall":22.65,"gov":20.0,"tech":24.5,"data":23.4},
    "DZA":{"overall":42.73,"gov":40.5,"tech":44.0,"data":43.6},
    "LBY":{"overall":25.41,"gov":23.0,"tech":27.5,"data":25.8},
    "MLI":{"overall":24.27,"gov":22.0,"tech":25.5,"data":25.3},
    "BFA":{"overall":23.55,"gov":21.5,"tech":24.5,"data":24.6},
    "NER":{"overall":21.32,"gov":19.0,"tech":22.5,"data":22.5},
    "TCD":{"overall":18.21,"gov":16.0,"tech":19.5,"data":19.1},
    "CAF":{"overall":15.42,"gov":13.0,"tech":17.0,"data":16.3},
    "SOM":{"overall":14.65,"gov":12.0,"tech":16.5,"data":15.5},
    "SSD":{"overall":13.84,"gov":11.5,"tech":15.0,"data":15.0},
    "GNQ":{"overall":26.77,"gov":24.5,"tech":28.0,"data":27.8},
    "STP":{"overall":22.32,"gov":20.0,"tech":23.5,"data":23.5},
    "CPV":{"overall":46.65,"gov":44.5,"tech":47.8,"data":47.7},
    "GMB":{"overall":28.43,"gov":26.5,"tech":29.5,"data":29.3},
    "GIN":{"overall":22.88,"gov":20.5,"tech":24.0,"data":24.1},
    "GNB":{"overall":16.66,"gov":14.5,"tech":18.0,"data":17.5},
    "LBR":{"overall":20.88,"gov":18.5,"tech":22.0,"data":22.1},
    "MRT":{"overall":27.54,"gov":25.5,"tech":28.5,"data":28.6},
    "BEN":{"overall":30.43,"gov":28.5,"tech":31.5,"data":31.3},
    "TGO":{"overall":29.77,"gov":27.5,"tech":31.0,"data":30.8},
    "SLE":{"overall":21.54,"gov":19.0,"tech":23.0,"data":22.6},
    "BDI":{"overall":17.32,"gov":15.0,"tech":18.5,"data":18.5},
    "COM":{"overall":19.66,"gov":17.5,"tech":21.0,"data":20.5},
    "DJI":{"overall":31.99,"gov":30.0,"tech":33.0,"data":32.9},
    "ERI":{"overall":15.88,"gov":13.5,"tech":17.0,"data":17.1},
    "MDG":{"overall":23.66,"gov":21.5,"tech":24.5,"data":25.0},
    "SYC":{"overall":42.88,"gov":40.5,"tech":44.0,"data":44.1},
    "LSO":{"overall":25.66,"gov":23.5,"tech":27.0,"data":26.5},
    "SWZ":{"overall":31.54,"gov":29.5,"tech":32.5,"data":32.6},
    "ETH":{"overall":34.21,"gov":32.0,"tech":35.5,"data":35.1},
    "RWA":{"overall":50.85,"gov":52.5,"tech":50.0,"data":50.0},
}

SOURCE_URL = "https://oxfordinsights.com/ai-readiness/ai-readiness-index/"

def collect(cache_dir):
    cache_file = cache_dir / "oxford_ai_v2.json"
    if cache_file.exists() and (time.time() - cache_file.stat().st_mtime) / 86400 < 30:
        logger.info("Oxford AI cache hit")
        return json.loads(cache_file.read_text())

    logger.info("Loading Oxford AI Readiness 2024 dataset…")
    data = {}
    for iso, vals in GAIR_2024.items():
        data[iso] = {
            "oxford_ai_readiness_score": {
                "value": vals["overall"], "year": 2024,
                "source": "Oxford Insights — GAIR 2024",
                "source_url": SOURCE_URL,
                "indicator_code": "GAIR_2024 overall",
                "is_estimate": False,
                "method": "Published annual dataset",
            },
            "oxford_government_score": {
                "value": vals["gov"], "year": 2024,
                "source": "Oxford Insights — GAIR 2024",
                "source_url": SOURCE_URL,
                "indicator_code": "GAIR_2024 government pillar",
                "is_estimate": False,
                "method": "Published sub-score",
            },
        }
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(data, ensure_ascii=False))
    return data
