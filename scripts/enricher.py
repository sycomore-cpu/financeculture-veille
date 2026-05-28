"""
Enricher: extracts structured opportunity data from raw scraped text.
Rule-based only — no AI API.
"""
import re
import logging
import os
from datetime import datetime
from typing import Optional
import dateparser
import yaml
from pathlib import Path

logger = logging.getLogger(__name__)

_config_path = Path(__file__).parent.parent / "config" / "keywords.yaml"
with open(_config_path, encoding="utf-8") as f:
    KEYWORDS = yaml.safe_load(f)


def _find_deadline(text: str) -> Optional[str]:
    patterns = [
        r"(?:deadline|date limite|clôture|fermeture|closing date|dépôt)[^\n:]*?:\s*([^\n,;]{5,60})",
        r"(?:soumettre avant|submit by|avant le|jusqu.au|until)\s+([^\n,;]{5,40})",
        r"(\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4})",
        r"(\d{1,2}\s+(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre|january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4})",
    ]
    today = datetime.now()
    for pat in patterns:
        matches = re.findall(pat, text, re.IGNORECASE)
        for m in matches:
            try:
                parsed = dateparser.parse(
                    m.strip(),
                    settings={"PREFER_DATES_FROM": "future", "RETURN_AS_TIMEZONE_AWARE": False}
                )
                if parsed and parsed.date() > today.date():
                    return parsed.strftime("%Y-%m-%d")
            except Exception:
                continue
    return None


def _find_montant(text: str) -> Optional[str]:
    patterns = [
        r"[\d\s]+(?:000|millions?|milliards?)?\s*(?:€|EUR|USD|\$|FCFA|XOF|MAD|CFA)",
        r"(?:montant|amount|grant|subvention|bourse)[^\n:]*?:\s*[\d\s,\.]+\s*(?:€|EUR|USD|\$|FCFA|XOF)?",
        r"(?:jusqu.à|up to|maximum)\s+[\d\s,\.]+\s*(?:€|EUR|USD|\$|FCFA)?",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(0)[:200].strip()
    return None


def _find_type(text: str) -> str:
    text_lower = text.lower()
    type_keywords = KEYWORDS.get("types", {})
    scores = {t: sum(1 for kw in kws if kw.lower() in text_lower)
              for t, kws in type_keywords.items()}
    best = max(scores, key=scores.get) if scores else "autre"
    return best if scores.get(best, 0) > 0 else "autre"


def _find_secteurs(text: str) -> list:
    text_lower = text.lower()
    found = [s for s, kws in KEYWORDS.get("secteurs", {}).items()
             if any(kw.lower() in text_lower for kw in kws)]
    return found or ["culture"]


def _find_stade(text: str) -> Optional[str]:
    text_lower = text.lower()
    for stade, kws in KEYWORDS.get("stades", {}).items():
        if any(kw.lower() in text_lower for kw in kws):
            return stade
    return None


def _find_difficulte(text: str) -> str:
    text_lower = text.lower()
    if any(kw.lower() in text_lower for kw in KEYWORDS.get("difficulte_elevee", [])):
        return "elevee"
    if any(kw.lower() in text_lower for kw in KEYWORDS.get("difficulte_faible", [])):
        return "faible"
    return "moyenne"


def _compute_confidence(item: dict) -> int:
    score = 0
    if item.get("titre") and len(item["titre"]) > 20: score += 20
    if item.get("deadline"):                           score += 25
    if item.get("montant_raw"):                        score += 15
    if item.get("type") and item["type"] != "autre":   score += 15
    if item.get("secteurs"):                           score += 10
    if item.get("organisme"):                          score += 10
    if item.get("lien_externe", "").startswith("http"): score += 5
    return min(score, 100)


def enrich(raw: dict) -> dict:
    """Enrich a raw scraped item into a structured opportunity dict."""
    text = (raw.get("raw_text") or "") + "\n" + (raw.get("raw_title") or "")

    # Extract clean title
    titre = raw.get("raw_title", "")[:255].strip()
    if raw.get("raw_text"):
        for line in raw["raw_text"].split("\n"):
            line = line.strip()
            if 15 < len(line) < 200 and not line.startswith("http"):
                titre = line
                break

    # Extract organisme
    organisme = raw.get("source_name", "")
    org_match = re.search(
        r"(?:organisé par|organized by|porteur|partenaire)[^\n:]*?:\s*([^\n,;]{5,100})",
        text, re.IGNORECASE
    )
    if org_match:
        organisme = org_match.group(1).strip()[:255]

    enriched = {
        "titre":          titre[:255],
        "organisme":      organisme[:255],
        "type":           _find_type(text),
        "secteurs":       _find_secteurs(text),
        "stade_requis":   _find_stade(text),
        "difficulte":     _find_difficulte(text),
        "montant_raw":    _find_montant(text),
        "deadline":       _find_deadline(text),
        "pays_eligibles": [raw.get("country")] if raw.get("country") else [],
        "lien_externe":   raw.get("detail_url", ""),
        "source_url":     raw.get("source_url", ""),
        "description":    text[:1000] if text else "",
        "date_collecte":  datetime.now().strftime("%Y-%m-%d"),
        "actif":          True,
    }
    enriched["confidence_score"] = _compute_confidence(enriched)
    return enriched
