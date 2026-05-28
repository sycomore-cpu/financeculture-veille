"""
Deduplicator: fuzzy matching against existing DB entries.
"""
import logging
from thefuzz import fuzz

logger = logging.getLogger(__name__)


def is_duplicate(new_opp: dict, existing_opps: list, threshold: int = 80):
    """Returns (is_dup: bool, matched: dict|None)."""
    new_titre = (new_opp.get("titre") or "").lower().strip()
    new_org   = (new_opp.get("organisme") or "").lower().strip()

    for existing in existing_opps:
        ex_titre = (existing.get("titre") or "").lower().strip()
        ex_org   = (existing.get("organisme") or "").lower().strip()

        title_score = fuzz.token_sort_ratio(new_titre, ex_titre)
        org_score   = fuzz.token_sort_ratio(new_org, ex_org) if (new_org and ex_org) else 0
        combined    = title_score * 0.7 + org_score * 0.3

        if combined >= threshold:
            logger.info(f"Duplicate: '{new_opp['titre']}' ~ '{existing['titre']}' ({combined:.0f})")
            return True, existing

        new_url = new_opp.get("lien_externe", "")
        ex_url  = existing.get("lien_externe", "")
        if new_url and ex_url and new_url == ex_url:
            return True, existing

    return False, None


def filter_new(candidates: list, existing_opps: list):
    """Split candidates into (new_opps, duplicate_opps)."""
    new_opps, duplicates = [], []
    for cand in candidates:
        is_dup, matched = is_duplicate(cand, existing_opps)
        if is_dup:
            cand["_duplicate_of"] = matched.get("id") if matched else None
            duplicates.append(cand)
        else:
            new_opps.append(cand)
    return new_opps, duplicates
