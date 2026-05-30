"""Min-max scaling utilities."""
import math


def min_max_normalize(values: list, value: float) -> float:
    """Returns 0..1 scaled value, or None if undefined."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    clean = [v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    if not clean:
        return None
    mn, mx = min(clean), max(clean)
    if mx == mn:
        return 0.5  # neutral when no variance
    return (value - mn) / (mx - mn)


def normalize_column(raw_data: dict, field: str, inverse: bool = False) -> dict:
    """Normalize one field across all countries. Returns {iso3: 0..1}."""
    vals = [raw_data[iso].get(field) for iso in raw_data]
    out  = {}
    for iso in raw_data:
        v = raw_data[iso].get(field)
        n = min_max_normalize(vals, v)
        if n is not None and inverse:
            n = 1.0 - n
        out[iso] = n
    return out
