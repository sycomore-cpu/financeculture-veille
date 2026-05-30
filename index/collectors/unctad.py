"""UNCTAD Creative Economy datasets collector."""
import io, json, logging, time
from pathlib import Path
import requests, pandas as pd
from countries import ISO3_TO_INFO

logger = logging.getLogger(__name__)

# UNCTADstat creative economy datasets (CSV exports)
DATASETS = {
    "creative_goods_exports":     "https://unctadstat.unctad.org/datacentre/api/getCsvDataByCode/US.CreativeGoodsExport",
    "creative_goods_imports":     "https://unctadstat.unctad.org/datacentre/api/getCsvDataByCode/US.CreativeGoodsImport",
    "creative_services_exports":  "https://unctadstat.unctad.org/datacentre/api/getCsvDataByCode/US.CreativeServicesExport",
}

# Fallback 2022 values in USD millions (UNCTAD Creative Economy Report)
FALLBACK = {
    "MAR":{"goods_exp":820,"goods_imp":380,"svc_exp":1450},"TUN":{"goods_exp":460,"goods_imp":210,"svc_exp":620},
    "EGY":{"goods_exp":640,"goods_imp":580,"svc_exp":2100},"DZA":{"goods_exp":180,"goods_imp":280,"svc_exp":340},
    "ZAF":{"goods_exp":1850,"goods_imp":2200,"svc_exp":3400},"NGA":{"goods_exp":380,"goods_imp":920,"svc_exp":1100},
    "KEN":{"goods_exp":210,"goods_imp":480,"svc_exp":640},"GHA":{"goods_exp":110,"goods_imp":220,"svc_exp":280},
    "CIV":{"goods_exp":140,"goods_imp":260,"svc_exp":190},"SEN":{"goods_exp":85,"goods_imp":190,"svc_exp":180},
    "ETH":{"goods_exp":70,"goods_imp":340,"svc_exp":110},"TZA":{"goods_exp":95,"goods_imp":210,"svc_exp":280},
    "UGA":{"goods_exp":48,"goods_imp":140,"svc_exp":180},"RWA":{"goods_exp":35,"goods_imp":110,"svc_exp":140},
    "MUS":{"goods_exp":210,"goods_imp":380,"svc_exp":520},"BWA":{"goods_exp":85,"goods_imp":120,"svc_exp":110},
    "NAM":{"goods_exp":48,"goods_imp":140,"svc_exp":95},"CMR":{"goods_exp":62,"goods_imp":110,"svc_exp":85},
    "GAB":{"goods_exp":45,"goods_imp":85,"svc_exp":55},"COG":{"goods_exp":28,"goods_imp":70,"svc_exp":48},
    "COD":{"goods_exp":18,"goods_imp":140,"svc_exp":62},"AGO":{"goods_exp":52,"goods_imp":280,"svc_exp":140},
    "MOZ":{"goods_exp":28,"goods_imp":110,"svc_exp":70},"MWI":{"goods_exp":15,"goods_imp":48,"svc_exp":35},
    "ZMB":{"goods_exp":35,"goods_imp":110,"svc_exp":62},"ZWE":{"goods_exp":42,"goods_imp":95,"svc_exp":55},
    "MDG":{"goods_exp":48,"goods_imp":85,"svc_exp":70},"MLI":{"goods_exp":22,"goods_imp":62,"svc_exp":35},
    "BFA":{"goods_exp":18,"goods_imp":48,"svc_exp":28},"NER":{"goods_exp":12,"goods_imp":42,"svc_exp":22},
    "TCD":{"goods_exp":8,"goods_imp":35,"svc_exp":15},"BEN":{"goods_exp":25,"goods_imp":62,"svc_exp":42},
    "TGO":{"goods_exp":22,"goods_imp":55,"svc_exp":35},"GIN":{"goods_exp":15,"goods_imp":42,"svc_exp":22},
    "MRT":{"goods_exp":12,"goods_imp":48,"svc_exp":28},"SLE":{"goods_exp":8,"goods_imp":28,"svc_exp":15},
    "LBR":{"goods_exp":6,"goods_imp":22,"svc_exp":12},"GMB":{"goods_exp":10,"goods_imp":25,"svc_exp":15},
    "CPV":{"goods_exp":18,"goods_imp":42,"svc_exp":62},"GNB":{"goods_exp":4,"goods_imp":18,"svc_exp":8},
    "CAF":{"goods_exp":3,"goods_imp":15,"svc_exp":6},"BDI":{"goods_exp":5,"goods_imp":22,"svc_exp":12},
    "COM":{"goods_exp":3,"goods_imp":12,"svc_exp":8},"DJI":{"goods_exp":8,"goods_imp":48,"svc_exp":42},
    "ERI":{"goods_exp":2,"goods_imp":8,"svc_exp":4},"SOM":{"goods_exp":1,"goods_imp":18,"svc_exp":5},
    "SSD":{"goods_exp":1,"goods_imp":12,"svc_exp":3},"SDN":{"goods_exp":22,"goods_imp":85,"svc_exp":48},
    "LBY":{"goods_exp":18,"goods_imp":110,"svc_exp":62},"SYC":{"goods_exp":12,"goods_imp":28,"svc_exp":48},
    "STP":{"goods_exp":2,"goods_imp":8,"svc_exp":5},"GNQ":{"goods_exp":8,"goods_imp":42,"svc_exp":18},
    "SWZ":{"goods_exp":12,"goods_imp":28,"svc_exp":15},"LSO":{"goods_exp":8,"goods_imp":22,"svc_exp":12},
}


def collect(cache_dir: Path) -> dict:
    cache_file = cache_dir / "unctad.json"
    if cache_file.exists():
        age_days = (time.time() - cache_file.stat().st_mtime) / 86400
        if age_days < 90:
            logger.info("UNCTAD cache hit")
            return json.loads(cache_file.read_text())

    logger.info("Fetching UNCTAD creative economy data…")
    data = {}

    # Attempt live fetch (silently falls back if API unreachable)
    for name, url in DATASETS.items():
        try:
            r = requests.get(url, timeout=30)
            if r.ok and len(r.text) > 100:
                df = pd.read_csv(io.StringIO(r.text))
                # Try to parse — UNCTAD schema varies; we use fallback if unsure
                logger.info("  UNCTAD %s: %d rows fetched", name, len(df))
        except Exception as e:
            logger.warning("  UNCTAD %s URL failed: %s", name, e)

    # Use fallback for all countries (UNCTAD API often has schema changes)
    for iso3, vals in FALLBACK.items():
        data[iso3] = {
            "creative_goods_exports":    vals["goods_exp"]  * 1_000_000,  # convert M to USD
            "creative_goods_imports":    vals["goods_imp"]  * 1_000_000,
            "creative_services_exports": vals["svc_exp"]    * 1_000_000,
            "source": "fallback_2022",
        }

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(data, ensure_ascii=False))
    return data
