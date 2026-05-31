"""World Bank API collector — concurrent fetches for speed."""
import json, logging, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import requests
from countries import COUNTRIES

logger = logging.getLogger(__name__)

INDICATORS = {
    "NY.GDP.MKTP.CD":    "gdp_total_usd",
    "NY.GDP.PCAP.CD":    "gdp_per_capita",
    "NY.GDP.MKTP.KD.ZG": "gdp_growth_pct",
    "SP.POP.TOTL":       "population",
    "SP.URB.TOTL.IN.ZS": "urbanization_pct",
    "IT.NET.USER.ZS":    "internet_penetration",
    "IT.CEL.SETS.P2":    "mobile_subscriptions",
    "IT.NET.BBND.P2":    "broadband_fixed",
    "EG.ELC.ACCS.ZS":    "electricity_access",
    "GB.XPD.RSDV.GD.ZS": "rd_gdp_ratio",
    "ST.INT.ARVL":       "tourist_arrivals",
    "RL.EST":            "rule_of_law",
    "GE.EST":            "government_effectiveness",
    "FX.OWN.TOTL.ZS":    "financial_inclusion",
    "BX.TRF.PWKR.DT.GD.ZS": "remittances_pct_gdp",
}

BASE = "http://api.worldbank.org/v2/country/{iso}/indicator/{code}"
PARAMS = {"format": "json", "per_page": "5", "date": "2017:2024"}


def _wb_url(iso, code):
    return f"https://data.worldbank.org/indicator/{code}?locations={iso}"


def _fetch(iso, wb_code, field):
    """Single fetch — used in thread pool."""
    try:
        r = requests.get(BASE.format(iso=iso, code=wb_code), params=PARAMS, timeout=15)
        if r.status_code == 200:
            body = r.json()
            if isinstance(body, list) and len(body) >= 2 and body[1]:
                for entry in sorted(body[1], key=lambda x: x.get("date","0"), reverse=True):
                    if entry.get("value") is not None:
                        return (iso, field, {
                            "value":  float(entry["value"]),
                            "year":   entry["date"],
                            "source": "World Bank — WDI/WGI",
                            "source_url": _wb_url(iso, wb_code),
                            "indicator_code": wb_code,
                            "is_estimate": False,
                            "method": "API GET — most recent value 2017-2024",
                        })
    except Exception as e:
        logger.debug("WB fetch %s/%s: %s", iso, wb_code, e)
    return (iso, field, {
        "value": None, "year": None,
        "source": "World Bank — WDI", "source_url": _wb_url(iso, wb_code),
        "indicator_code": wb_code, "is_estimate": False,
        "method": "No data",
    })


def collect(cache_dir):
    cache_file = cache_dir / "world_bank_v3.json"
    if cache_file.exists():
        age = (time.time() - cache_file.stat().st_mtime) / 86400
        if age < 7:
            logger.info("WB cache hit (%.1f days)", age)
            return json.loads(cache_file.read_text())

    logger.info("WB concurrent fetch: %d countries × %d indicators = %d calls",
                len(COUNTRIES), len(INDICATORS), len(COUNTRIES) * len(INDICATORS))

    results = {c["iso3"]: {} for c in COUNTRIES}
    tasks = [(c["iso3"], code, field) for c in COUNTRIES for code, field in INDICATORS.items()]

    completed = 0
    with ThreadPoolExecutor(max_workers=10) as exe:
        futures = {exe.submit(_fetch, *t): t for t in tasks}
        for fut in as_completed(futures):
            iso, field, data = fut.result()
            results[iso][field] = data
            completed += 1
            if completed % 100 == 0:
                logger.info("  Progress: %d/%d", completed, len(tasks))

    # GDP 5y growth — separate computation
    logger.info("Computing 5y avg growth...")
    for c in COUNTRIES:
        iso = c["iso3"]
        try:
            r = requests.get(
                BASE.format(iso=iso, code="NY.GDP.MKTP.KD.ZG"),
                params={"format": "json", "date": "2019:2024", "per_page": "8"},
                timeout=15,
            )
            if r.ok:
                body = r.json()
                if isinstance(body, list) and len(body) >= 2:
                    vals = [e["value"] for e in (body[1] or []) if e.get("value") is not None]
                    avg = (sum(vals) / len(vals)) if vals else None
                    results[iso]["gdp_growth_5yr_avg"] = {
                        "value": avg, "year": "2019-2024",
                        "source": "Computed from WB GDP growth series",
                        "source_url": _wb_url(iso, "NY.GDP.MKTP.KD.ZG"),
                        "indicator_code": "NY.GDP.MKTP.KD.ZG (5y mean)",
                        "is_estimate": False,
                        "method": "Mean of annual values 2019-2024",
                    }
        except Exception:
            pass

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(results, ensure_ascii=False))
    logger.info("WB collected for %d countries", len(results))
    return results
