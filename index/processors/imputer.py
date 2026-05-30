"""Missing value imputation (regional → continental median)."""
import statistics
from countries import COUNTRIES, ISO3_TO_INFO


def _median(vals):
    clean = [v for v in vals if v is not None]
    return statistics.median(clean) if clean else None


def impute(raw_data: dict, field: str) -> tuple:
    """
    Returns (imputed_data, flags) where flags is {iso3: 'exact'|'imputed'|'imputed_continental'|'missing'}.
    """
    flags = {}
    out   = {iso: raw_data.get(iso, {}).get(field) for iso in raw_data}

    # 1. Mark exact values
    for iso, v in out.items():
        if v is not None:
            flags[iso] = "exact"

    # 2. Regional median for missing
    by_region = {}
    for c in COUNTRIES:
        by_region.setdefault(c["subregion"], []).append(c["iso3"])
    region_med = {
        sub: _median([out.get(iso) for iso in isos])
        for sub, isos in by_region.items()
    }

    for iso, v in list(out.items()):
        if v is None:
            sub = ISO3_TO_INFO.get(iso, {}).get("subregion")
            rm  = region_med.get(sub)
            if rm is not None:
                out[iso] = rm
                flags[iso] = "imputed"

    # 3. Continental median fallback
    cont_med = _median(list(out.values()))
    for iso, v in list(out.items()):
        if v is None and cont_med is not None:
            out[iso] = cont_med
            flags[iso] = "imputed_continental"
        elif v is None:
            flags[iso] = "missing"

    return out, flags
