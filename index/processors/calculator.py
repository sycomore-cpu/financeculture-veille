"""Compute 5 dimensions and R per Dombou, Jekinnou & Bassy (2025).
v2 : removed subjective/circular proxies. Reweighted using only verifiable data.
"""
import math, logging
from processors.normalizer import normalize_column, min_max_normalize
from processors.imputer import impute

logger = logging.getLogger(__name__)

ALPHA = BETA = GAMMA = DELTA = 0.25

# ── Dimension specs : (field, weight, inverse) ───────────────────────────────
# Only objective, verifiable indicators. No FC opportunities count, no festival
# estimates, no subjective ICC programs score.

X_FIN_FIELDS = [
    ("financial_inclusion",              2.5, False),  # WB Findex (real data)
    ("remittances_pct_gdp",              1.5, False),  # WB diaspora flows
    ("has_national_icc_fund",            1.5, False),  # curated binary
    ("ratified_unesco_2005",             0.5, False),  # curated binary
    ("has_collective_management_society",1.0, False),  # curated binary
]
X_FIN_DIVISOR = 7.0

X_DIG_FIELDS = [
    ("internet_penetration",   3.0, False),  # WB
    ("mobile_subscriptions",   2.5, False),  # WB
    ("broadband_fixed",        1.5, False),  # WB
]
X_DIG_DIVISOR = 7.0

X_AI_FIELDS = [
    ("oxford_ai_readiness_score", 3.0, False),  # Oxford 2024
    ("oxford_government_score",   1.5, False),  # Oxford 2024 pillar
    ("rd_gdp_ratio",              1.0, False),  # WB
    ("electricity_access",        0.5, False),  # WB (basic requirement)
]
X_AI_DIVISOR = 6.0

X_GOV_FIELDS = [
    ("rule_of_law",              2.0, False),  # WB WGI
    ("government_effectiveness", 1.5, False),  # WB WGI
    ("cpi_score",                2.0, False),  # TI 2024
    ("wipo_ip_score",            1.5, False),  # WIPO GII sub-pillar
    ("ratified_unesco_2005",     0.5, False),  # curated
    ("has_collective_management_society", 1.0, False),
]
X_GOV_DIVISOR = 8.5

X_MKT_FIELDS = [
    ("creative_goods_exports",     2.0, False),  # UNCTAD real
    ("creative_services_exports",  2.5, False),  # UNCTAD real
    ("wipo_gii_score",             1.5, False),  # WIPO 2024
    ("gdp_growth_5yr_avg",         1.0, False),  # WB
    ("tourist_arrivals",           0.5, False),  # WB
    ("domestic_market_size_log",   1.5, False),  # log10(GDP × pop adj.)
]
X_MKT_DIVISOR = 9.0


def _weighted_dim(norm, specs, divisor, iso):
    total, used = 0.0, 0.0
    for field, w, inverse in specs:
        v = norm.get(field, {}).get(iso)
        if v is None: continue
        total += v * w
        used  += w
    if used == 0: return 0.0
    return min(1.0, total / divisor)


def compute_derived(raw):
    """Derive log-scaled domestic market size from GDP × pop (transparent proxy)."""
    for iso, vals in raw.items():
        gdp = vals.get("gdp_per_capita", {}).get("value") if isinstance(vals.get("gdp_per_capita"), dict) else vals.get("gdp_per_capita")
        pop = vals.get("population", {}).get("value") if isinstance(vals.get("population"), dict) else vals.get("population")
        if gdp and pop and gdp > 0 and pop > 0:
            total_economy = gdp * pop  # USD total
            # Use log10 to compress range (e.g. South Africa $400B vs Comoros $1B)
            vals["domestic_market_size_log"] = {
                "value": math.log10(total_economy),
                "year": "computed",
                "source": "Computed from WB GDP/cap × population",
                "source_url": "",
                "indicator_code": "log10(gdp_per_capita × population)",
                "is_estimate": True,
                "method": "Mathematical derivation",
            }
        else:
            vals["domestic_market_size_log"] = {"value": None}
    return raw


def _get_val(raw_cell):
    """Extract numeric value whether cell is dict or scalar."""
    if isinstance(raw_cell, dict):
        return raw_cell.get("value")
    return raw_cell


def compute_all(raw):
    """Main compute. Note: no longer takes fc_opp_counts (removed)."""
    raw = compute_derived(raw)

    # Flatten to scalar values for normalization+imputation
    flat = {}
    for iso, vals in raw.items():
        flat[iso] = {}
        for k, v in vals.items():
            flat[iso][k] = _get_val(v)

    # All fields used
    all_fields = set()
    for specs in (X_FIN_FIELDS, X_DIG_FIELDS, X_AI_FIELDS, X_GOV_FIELDS, X_MKT_FIELDS):
        for f, _, _ in specs:
            all_fields.add(f)

    # Impute then normalize
    norm_fields = {}
    flags = {iso: {} for iso in raw}
    for field in all_fields:
        imputed, fld_flags = impute(flat, field)
        for iso, fl in fld_flags.items():
            flags[iso][field] = fl
        for iso, v in imputed.items():
            flat[iso][field] = v
        vals = [imputed.get(iso) for iso in imputed]
        norm = {iso: min_max_normalize(vals, imputed.get(iso)) for iso in imputed}
        norm_fields[field] = norm

    # Compute dimensions
    dims = {}
    for iso in raw:
        x_fin = _weighted_dim(norm_fields, X_FIN_FIELDS, X_FIN_DIVISOR, iso)
        x_dig = _weighted_dim(norm_fields, X_DIG_FIELDS, X_DIG_DIVISOR, iso)
        x_ai  = _weighted_dim(norm_fields, X_AI_FIELDS,  X_AI_DIVISOR,  iso)
        x_gov = _weighted_dim(norm_fields, X_GOV_FIELDS, X_GOV_DIVISOR, iso)
        x_mkt = _weighted_dim(norm_fields, X_MKT_FIELDS, X_MKT_DIVISOR, iso)

        eps = 1e-3
        f = max(x_fin, eps); d = max(x_dig, eps)
        a = max(x_ai, eps);  g = max(x_gov, eps); m = max(x_mkt, eps)
        R = (f ** ALPHA) * (d ** BETA) * ((a * g) ** GAMMA) * (m ** DELTA)

        dims[iso] = {
            "x_fin": round(x_fin, 4), "x_dig": round(x_dig, 4),
            "x_ai":  round(x_ai, 4),  "x_gov": round(x_gov, 4),
            "x_mkt": round(x_mkt, 4),
            "R":     round(R, 4),
            "fragility": round(1/R, 4) if R > 0 else None,
        }

    # Normalize R to 0-100
    rs = [d["R"] for d in dims.values() if d["R"] is not None]
    for iso, d in dims.items():
        n = min_max_normalize(rs, d["R"]) if d["R"] is not None else None
        d["resilience_score"] = round((n or 0) * 100, 2)

    # Rank
    sorted_iso = sorted(dims.keys(), key=lambda i: dims[i]["resilience_score"] or -1, reverse=True)
    for rank, iso in enumerate(sorted_iso, start=1):
        dims[iso]["rank_africa"] = rank

    # Update raw with imputed values for output
    for iso in raw:
        for field in all_fields:
            if field not in raw[iso] or not isinstance(raw[iso].get(field), dict):
                raw[iso][field] = {
                    "value": flat[iso].get(field),
                    "year": None,
                    "source": "Curated / Imputed",
                    "source_url": "",
                    "is_estimate": True,
                    "method": flags[iso].get(field, "unknown"),
                }

    return dims, flags, raw, norm_fields
