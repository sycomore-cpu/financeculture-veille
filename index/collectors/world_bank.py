"""World Bank Open Data API collector (no API key required)."""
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
    "SL.UEM.TOTL.ZS":    "unemployment_pct",
    "IT.NET.USER.ZS":    "internet_penetration",
    "IT.CEL.SETS.P2":    "mobile_subscriptions",
    "IT.NET.BBND.P2":    "broadband_fixed",
    "EG.ELC.ACCS.ZS":    "electricity_access",
    "GB.XPD.RSDV.GD.ZS": "rd_gdp_ratio",
    "IC.REG.DURS":       "business_start_days",
    "ST.INT.ARVL":       "tourist_arrivals",
    "RL.EST":            "rule_of_law",
    "FX.OWN.TOTL.ZS":   "financial_inclusion",  # Global Findex / WB
}

BASE = "http://api.worldbank.org/v2/country/{iso}/indicator/{code}"
PARAMS = {"date": "2017:2024", "format": "json", "per_page": "10", "mrv": "1"}


def _fetch_with_retry(url: str, params: dict, retries: int = 3) -> list:
    """Fetch World Bank endpoint with exponential back-off."""
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=20)
            r.raise_for_status()
            body = r.json()
            if isinstance(body, list) and len(body) >= 2:
                return body[1] or []
        except Exception as e:
            wait = 2 ** attempt
            logger.warning("WB fetch error (attempt %d): %s — retrying in %ds", attempt + 1, e, wait)
            time.sleep(wait)
    return []


def _best_value(entries: list) -> tuple:
    """Return (value, year) for the most recent non-null entry."""
    for entry in sorted(entries, key=lambda x: x.get("date", "0"), reverse=True):
        if entry.get("value") is not None:
            return float(entry["value"]), entry["date"]
    return None, None


def collect(cache_dir: Path) -> dict:
    """Collect WB indicators for all 54 countries. Returns nested dict."""
    cache_file = cache_dir / "world_bank_raw.json"
    if cache_file.exists():
        age_days = (time.time() - cache_file.stat().st_mtime) / 86400
        if age_days < 90:
            logger.info("WB cache hit (%.0f days old)", age_days)
            return json.loads(cache_file.read_text())

    logger.info("Fetching World Bank data for %d countries × %d indicators…",
                len(COUNTRIES), len(INDICATORS))
    results = {}

    for country in COUNTRIES:
        iso = country["iso3"]
        results[iso] = {}
        for wb_code, field_name in INDICATORS.items():
            url = BASE.format(iso=iso, code=wb_code)
            entries = _fetch_with_retry(url, PARAMS)
            value, year = _best_value(entries)
            results[iso][field_name]           = value
            results[iso][f"{field_name}_year"] = year
            results[iso][f"{field_name}_flag"] = (
                "exact" if value is not None else "missing"
            )
            time.sleep(0.4)  # polite rate-limiting

        # Derived: 5-year average GDP growth
        growth_entries = _fetch_with_retry(
            BASE.format(iso=iso, code="NY.GDP.MKTP.KD.ZG"),
            {**PARAMS, "date": "2019:2024", "per_page": "6"},
        )
        values = [e["value"] for e in growth_entries if e.get("value") is not None]
        results[iso]["gdp_growth_5yr_avg"] = (sum(values) / len(values)) if values else None

        logger.info("  WB ✓ %s", iso)

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(results, ensure_ascii=False))
    return results
