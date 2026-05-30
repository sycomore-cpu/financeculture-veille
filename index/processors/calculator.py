"""Compute the 5 dimensions and R index per Dombou et al. (2025)."""
import math, logging
from processors.normalizer import normalize_column, min_max_normalize
from processors.imputer import impute

logger = logging.getLogger(__name__)

ALPHA = BETA = GAMMA = DELTA = 0.25

# ── Dimension specs: (field, weight, inverse) ────────────────────────────────

X_FIN_FIELDS = [
    ("budget_culture_gdp",         2.0, False),
    ("financial_inclusion",        1.5, False),
    ("odf_culture_oda",            1.0, False),
    ("fc_opportunities_count",     1.5, False),
    ("has_national_icc_fund",      1.0, False),
]
X_FIN_DIVISOR = 7.0

X_DIG_FIELDS = [
    ("internet_penetration",       2.0, False),
    ("mobile_subscriptions",       1.5, False),
    ("mobile_money_rate",          1.5, False),
    ("broadband_fixed",            1.0, False),
    ("unctad_ecommerce_index",     1.0, False),
]
X_DIG_DIVISOR = 7.0

X_AI_FIELDS = [
    ("oxford_ai_readiness_score",  3.0, False),
    ("rd_gdp_ratio",               1.5, False),
    ("electricity_access",         1.0, False),
    ("afrihubs_count",             0.5, False),
]
X_AI_DIVISOR = 6.0

X_GOV_FIELDS = [
    ("wipo_ip_score",                 2.0, False),
    ("cpi_score",                     2.0, False),
    ("rule_of_law",                   2.0, False),
    ("ratified_unesco_2005",          0.5, False),
    ("has_culture_ministry",          0.5, False),
    ("n_public_icc_programs_score",   1.5, False),
    ("has_collective_management_society", 1.0, False),
    ("business_start_days",           1.0, True),  # inverse: fewer days = better
]
X_GOV_DIVISOR = 10.5

X_MKT_FIELDS = [
    ("creative_goods_exports",       2.0, False),
    ("creative_services_exports",    2.0, False),
    ("gdp_growth_5yr_avg",           1.5, False),
    ("wipo_gii_score",               1.0, False),
    ("tourist_arrivals",             1.0, False),
    ("n_international_festivals",    1.0, False),
    ("domestic_market_estimate",     1.5, False),
]
X_MKT_DIVISOR = 10.0


def _weighted_dim(norm_fields: dict, specs: list, divisor: float, iso3: str) -> float:
    total = 0.0
    used  = 0.0
    for field, w, inverse in specs:
        v = norm_fields.get(field, {}).get(iso3)
        if v is None:
            continue
        total += v * w
        used  += w
    if used == 0:
        return 0.0
    return min(1.0, total / divisor)


def compute_derived_fields(raw: dict) -> dict:
    """Compute derived fields like domestic_market_estimate."""
    for iso, vals in raw.items():
        gdp_pc  = vals.get("gdp_per_capita")
        pop     = vals.get("population")
        if gdp_pc is not None and pop is not None:
            vals["domestic_market_estimate"] = gdp_pc * pop * 0.02
        else:
            vals["domestic_market_estimate"] = None
    return raw


def compute_all(raw: dict, fc_opp_counts: dict) -> tuple:
    """
    Args:
      raw           : {iso3: {field: value}}
      fc_opp_counts : {iso3: int} — opportunities in FC database per country
    Returns:
      (dimensions, flags)
        dimensions : {iso3: {x_fin, x_dig, x_ai, x_gov, x_mkt, R, resilience_score, rank}}
        flags      : {iso3: {field: 'exact'|'imputed'|...}}
    """
    raw = compute_derived_fields(raw)

    # Inject FC opportunities count
    for iso in raw:
        raw[iso]["fc_opportunities_count"] = fc_opp_counts.get(iso, 0)

    # Collect all unique fields used
    all_fields = set()
    for specs in (X_FIN_FIELDS, X_DIG_FIELDS, X_AI_FIELDS, X_GOV_FIELDS, X_MKT_FIELDS):
        for field, _, _ in specs:
            all_fields.add(field)

    # 1. Impute missing values per field, then normalize
    norm_fields = {}
    flags = {iso: {} for iso in raw}
    for field in all_fields:
        imputed, fld_flags = impute(raw, field)
        for iso, fl in fld_flags.items():
            flags[iso][field] = fl
        # Update raw with imputed for record
        for iso, v in imputed.items():
            raw[iso][field] = v
        # Normalize
        vals = [imputed.get(iso) for iso in imputed]
        norm = {iso: min_max_normalize(vals, imputed.get(iso)) for iso in imputed}
        norm_fields[field] = norm

    # 2. Compute dimensions
    dims = {}
    for iso in raw:
        x_fin = _weighted_dim(norm_fields, X_FIN_FIELDS, X_FIN_DIVISOR, iso)
        x_dig = _weighted_dim(norm_fields, X_DIG_FIELDS, X_DIG_DIVISOR, iso)
        x_ai  = _weighted_dim(norm_fields, X_AI_FIELDS,  X_AI_DIVISOR,  iso)
        x_gov = _weighted_dim(norm_fields, X_GOV_FIELDS, X_GOV_DIVISOR, iso)
        x_mkt = _weighted_dim(norm_fields, X_MKT_FIELDS, X_MKT_DIVISOR, iso)

        # Avoid 0^alpha = 0 totally killing the product: floor at tiny epsilon
        eps = 1e-4
        f = max(x_fin, eps); d = max(x_dig, eps)
        a = max(x_ai,  eps); g = max(x_gov, eps); m = max(x_mkt, eps)

        try:
            R = (f ** ALPHA) * (d ** BETA) * ((a * g) ** GAMMA) * (m ** DELTA)
        except Exception:
            R = None

        dims[iso] = {
            "x_fin": round(x_fin, 4),
            "x_dig": round(x_dig, 4),
            "x_ai":  round(x_ai, 4),
            "x_gov": round(x_gov, 4),
            "x_mkt": round(x_mkt, 4),
            "R":     round(R, 4) if R else None,
            "fragility": round(1.0/R, 4) if R and R > 0 else None,
        }

    # 3. Normalize R to 0..100 for resilience score
    rs = [dims[i]["R"] for i in dims if dims[i]["R"] is not None]
    for iso in dims:
        R = dims[iso]["R"]
        if R is not None and rs:
            n = min_max_normalize(rs, R)
            dims[iso]["resilience_score"] = round((n or 0) * 100, 2)
        else:
            dims[iso]["resilience_score"] = None

    # 4. Rank by resilience_score (descending)
    sorted_iso = sorted(
        dims.keys(),
        key=lambda i: dims[i]["resilience_score"] or -1,
        reverse=True,
    )
    for rank, iso in enumerate(sorted_iso, start=1):
        dims[iso]["rank_africa"] = rank

    return dims, flags
