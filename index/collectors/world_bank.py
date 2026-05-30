"""World Bank API collector with per-country source deep links."""
import json, logging, time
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
    "FP.CPI.TOTL.ZG":    "inflation_pct",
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
    # Cultural & creative trade
    "TX.VAL.OTHR.ZS.WT": "creative_services_exports_pct",
    # ICT services exports (proxy for digital services in culture)
    "TX.VAL.ICTG.ZS.UN": "ict_goods_exports_pct",
}

BASE = "http://api.worldbank.org/v2/country/{iso}/indicator/{code}"
PARAMS = {"date": "2017:2024", "format": "json", "per_page": "10", "mrv": "1"}


def _fetch_with_retry(url, params, retries=3):
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=20)
            r.raise_for_status()
            body = r.json()
            if isinstance(body, list) and len(body) >= 2:
                return body[1] or []
        except Exception as e:
            wait = 2 ** attempt
            logger.warning("WB fetch attempt %d: %s — retrying in %ds", attempt + 1, e, wait)
            time.sleep(wait)
    return []


def _best_value(entries):
    for entry in sorted(entries, key=lambda x: x.get("date", "0"), reverse=True):
        if entry.get("value") is not None:
            return float(entry["value"]), entry["date"]
    return None, None


def _wb_indicator_url(iso, code):
    """Deep link to the indicator page for a specific country."""
    return f"https://data.worldbank.org/indicator/{code}?locations={iso}"


def collect(cache_dir):
    cache_file = cache_dir / "world_bank_v2.json"
    if cache_file.exists():
        age = (time.time() - cache_file.stat().st_mtime) / 86400
        if age < 7:  # cache 7 days for fresh runs
            logger.info("WB cache hit (%.1f days)", age)
            return json.loads(cache_file.read_text())

    logger.info("Fetching WB data for %d countries × %d indicators…", len(COUNTRIES), len(INDICATORS))
    results = {}

    for country in COUNTRIES:
        iso = country["iso3"]
        results[iso] = {}
        for wb_code, field in INDICATORS.items():
            entries = _fetch_with_retry(
                BASE.format(iso=iso, code=wb_code), PARAMS,
            )
            value, year = _best_value(entries)
            results[iso][field] = {
                "value":  value,
                "year":   year,
                "source": "World Bank — WDI/WGI",
                "source_url": _wb_indicator_url(iso, wb_code),
                "indicator_code": wb_code,
                "is_estimate": False,
                "method": "API GET — most recent value 2017-2024",
            }
            time.sleep(0.3)

        # Derived 5-year mean growth
        growth = _fetch_with_retry(
            BASE.format(iso=iso, code="NY.GDP.MKTP.KD.ZG"),
            {**PARAMS, "date": "2019:2024", "per_page": "6"},
        )
        vals = [e["value"] for e in growth if e.get("value") is not None]
        results[iso]["gdp_growth_5yr_avg"] = {
            "value":  (sum(vals) / len(vals)) if vals else None,
            "year":   "2019-2024",
            "source": "Computed from WB GDP growth series",
            "source_url": _wb_indicator_url(iso, "NY.GDP.MKTP.KD.ZG"),
            "indicator_code": "NY.GDP.MKTP.KD.ZG (5y mean)",
            "is_estimate": False,
            "method": "Mean of 6 annual values 2019-2024",
        }

        logger.info("  WB ✓ %s", iso)

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(results, ensure_ascii=False))
    return results
