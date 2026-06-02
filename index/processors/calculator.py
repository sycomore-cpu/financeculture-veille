"""Compute 5 dimensions and R per Dombou, Jekinnou & Bassy (2025).
v4 : Elasticities refined via NotebookLM documentary review.
     α=0.35 (financing dominant) · γ=0.25 (gov·AI) · β=0.20 (digital) · δ=0.20 (market).
"""
import math, logging
from processors.normalizer import normalize_column, min_max_normalize
from processors.imputer import impute

logger = logging.getLogger(__name__)

# ── New elasticities from NotebookLM documentary review ──────────────────────
ALPHA = 0.35   # x_fin — Goulot d'étranglement n°1 (63% des entreprises)
BETA  = 0.20   # x_dig — Distribution, mais fracture digitale
GAMMA = 0.25   # x_AI · x_gov — Prérequis légal absolu
DELTA = 0.20   # x_mkt — Potentiel ZLECAf mais part export 2.9%

assert abs(ALPHA + BETA + GAMMA + DELTA - 1.0) < 1e-9, "Elasticities must sum to 1"

X_FIN_FIELDS = [
    ("financial_inclusion",              2.5, False),
    ("remittances_pct_gdp",              1.5, False),
    ("has_national_icc_fund",            1.5, False),
    ("ratified_unesco_2005",             0.5, False),
    ("has_collective_management_society",1.0, False),
]
X_FIN_DIVISOR = 7.0

X_DIG_FIELDS = [
    ("internet_penetration",   3.0, False),
    ("mobile_subscriptions",   2.5, False),
    ("broadband_fixed",        1.5, False),
]
X_DIG_DIVISOR = 7.0

X_AI_FIELDS = [
    ("oxford_ai_readiness_score", 3.0, False),
    ("oxford_government_score",   1.5, False),
    ("rd_gdp_ratio",              1.0, False),
    ("electricity_access",        0.5, False),
]
X_AI_DIVISOR = 6.0

# x_gov v4 — pure Heritage 2026 + TI + WIPO (no WB WGI deprecated codes)
X_GOV_FIELDS = [
    ("heritage_rule_of_law_proxy",        3.0, False),  # PR + JE avg
    ("heritage_government_integrity",     2.5, False),  # GI
    ("cpi_score",                         2.0, False),  # TI 2024
    ("wipo_ip_score",                     1.5, False),  # WIPO 2024
    ("ratified_unesco_2005",              0.5, False),
    ("has_collective_management_society", 1.0, False),
]
X_GOV_DIVISOR = 10.5

X_MKT_FIELDS = [
    ("creative_goods_exports",     2.0, False),
    ("creative_services_exports",  2.5, False),
    ("wipo_gii_score",             1.5, False),
    ("gdp_growth_5yr_avg",         1.0, False),
    ("tourist_arrivals",           0.5, False),
    ("domestic_market_size_log",   1.5, False),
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
    for iso, vals in raw.items():
        gdp = vals.get("gdp_per_capita", {}).get("value") if isinstance(vals.get("gdp_per_capita"), dict) else vals.get("gdp_per_capita")
        pop = vals.get("population", {}).get("value") if isinstance(vals.get("population"), dict) else vals.get("population")
        if gdp and pop and gdp > 0 and pop > 0:
            vals["domestic_market_size_log"] = {
                "value": math.log10(gdp * pop),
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


def _get_val(cell):
    if isinstance(cell, dict): return cell.get("value")
    return cell


def compute_all(raw):
    raw = compute_derived(raw)

    flat = {iso: {k: _get_val(v) for k, v in vals.items()} for iso, vals in raw.items()}

    all_fields = set()
    for specs in (X_FIN_FIELDS, X_DIG_FIELDS, X_AI_FIELDS, X_GOV_FIELDS, X_MKT_FIELDS):
        for f, _, _ in specs:
            all_fields.add(f)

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
        # Multiplicative resilience function with NEW elasticities
        R = (f ** ALPHA) * (d ** BETA) * ((a * g) ** GAMMA) * (m ** DELTA)

        dims[iso] = {
            "x_fin": round(x_fin, 4), "x_dig": round(x_dig, 4),
            "x_ai":  round(x_ai, 4),  "x_gov": round(x_gov, 4),
            "x_mkt": round(x_mkt, 4),
            "R":     round(R, 4),
            "fragility": round(1/R, 4) if R > 0 else None,
        }

    rs = [d["R"] for d in dims.values() if d["R"] is not None]
    for iso, d in dims.items():
        n = min_max_normalize(rs, d["R"]) if d["R"] is not None else None
        d["resilience_score"] = round((n or 0) * 100, 2)

    sorted_iso = sorted(dims.keys(), key=lambda i: dims[i]["resilience_score"] or -1, reverse=True)
    for rank, iso in enumerate(sorted_iso, start=1):
        dims[iso]["rank_africa"] = rank

    # Propagate imputed values back into raw for transparency in exports
    for iso in raw:
        for field in all_fields:
            imputed_val = flat[iso].get(field)
            status = flags.get(iso, {}).get(field, "unknown")

            if field not in raw[iso] or not isinstance(raw[iso].get(field), dict):
                # Field was not present at all
                raw[iso][field] = {
                    "value": imputed_val, "year": None,
                    "source": "Curated / Imputed",
                    "source_url": "",
                    "is_estimate": True,
                    "method": status,
                }
            else:
                # Field exists. If it was imputed, update value + add note
                cell = raw[iso][field]
                if status in ("imputed", "imputed_continental") and imputed_val is not None:
                    cell["value_original"] = cell.get("value")  # preserve original (None)
                    cell["value"] = imputed_val
                    cell["is_estimate"] = True
                    cell["imputation"] = status
                    cell["method"] = cell.get("method", "") + f" | Imputation: {status}"

    return dims, flags, raw, norm_fields
