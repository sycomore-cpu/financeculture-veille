"""
Extractor: uses Gemini 2.5 Flash to extract structured opportunities from page text.
"""
import json
import logging
import re
import time
import requests

logger = logging.getLogger(__name__)

GEMINI_MODEL   = "gemini-2.5-flash"
GEMINI_URL     = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"

# ── Rate limiter: 7s between calls (gemini-2.5-flash free tier = 10 RPM) ─────
_last_call_ts: float = 0.0
RATE_INTERVAL: float = 7.0


def _rate_limit():
    global _last_call_ts
    elapsed = time.time() - _last_call_ts
    if elapsed < RATE_INTERVAL:
        time.sleep(RATE_INTERVAL - elapsed)
    _last_call_ts = time.time()


EXTRACTION_PROMPT = """Tu analyses le contenu d'une page web pour en extraire des opportunités de financement culturel.

URL source : {url}
Organisme : {source_name}

CONTENU :
---
{content}
---

Extrais TOUTES les vraies opportunités de financement actives (appels à projets, subventions, bourses, résidences artistiques, prix, programmes d'accompagnement).
IGNORE : menus, descriptions génériques de l'organisme, projets déjà clôturés, actualités sans financement.

Pour chaque opportunité, retourne un objet JSON avec :
- "titre" : nom exact de l'appel ou de la bourse (obligatoire, min 10 caractères)
- "organisme" : nom de l'organisme financeur
- "type" : subvention | bourse | prix | appel_projets | residence | formation | microcredit | autre
- "description" : 2-4 phrases : ce que finance l'opportunité, pour qui, critères d'éligibilité principaux
- "secteurs" : liste parmi [musique, audiovisuel, arts_vivants, arts_visuels, litterature, patrimoine, numerique, artisanat, mode, diversifie]
- "pays_eligibles" : liste de pays/régions (ex: ["Sénégal", "Afrique subsaharienne"])
- "stade_requis" : idee | creation | production | diffusion | null
- "difficulte" : faible | moyenne | elevee | tres_elevee
- "montant_raw" : montant exact mentionné (ex: "10 000 €") ou null
- "deadline" : date limite YYYY-MM-DD ou null
- "url_candidature" : URL directe pour candidater ou null
- "confidence_score" : entier 0-100 (100 si tous les champs clés présents, -15 par champ manquant)

Réponds UNIQUEMENT avec un tableau JSON valide. Si aucune opportunité trouvée : []"""

CULTURE_SIGNALS = [
    'appel', 'bourse', 'subvention', 'grant', 'financement', 'candidature',
    'culture', 'artiste', 'créateur', 'résidence', 'residency', 'award',
    'funding', 'fellowship', 'prix', 'programme', 'appui', 'call for',
]


def is_relevant_page(text: str) -> bool:
    t = text.lower()
    return sum(1 for kw in CULTURE_SIGNALS if kw in t) >= 2


def extract(text: str, source_url: str, source_name: str, api_key: str,
            max_chars: int = 14000) -> list:
    """Send page text to Gemini → list of opportunity dicts. Returns [] on failure."""
    if not text or len(text.strip()) < 150:
        logger.debug("Skipping — content too short: %s", source_url)
        return []

    if not is_relevant_page(text):
        logger.debug("Skipping — no culture/funding signals: %s", source_url)
        return []

    content = text[:max_chars]
    prompt = EXTRACTION_PROMPT.format(
        url=source_url,
        source_name=source_name,
        content=content,
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1},
    }

    _rate_limit()   # enforce rate limit

    for attempt in range(4):
        try:
            resp = requests.post(
                GEMINI_URL,
                params={"key": api_key},
                json=payload,
                timeout=60,
            )

            if resp.status_code == 429:
                wait = 30 * (attempt + 1)
                logger.warning("Gemini 429 quota — attente %ds", wait)
                time.sleep(wait)
                _last_call_ts = time.time()
                continue

            if resp.status_code == 503:
                wait = 15 * (attempt + 1)
                logger.warning("Gemini 503 high demand — attente %ds", wait)
                time.sleep(wait)
                _last_call_ts = time.time()
                continue

            resp.raise_for_status()
            data = resp.json()
            raw = data["candidates"][0]["content"]["parts"][0]["text"]
            # Strip markdown fences if present
            raw = re.sub(r"```(?:json)?\s*|\s*```", "", raw).strip()
            # Extract JSON array (handle cases where model adds preamble)
            match = re.search(r'\[.*\]', raw, re.DOTALL)
            if match:
                raw = match.group(0)
            opps = json.loads(raw)
            if isinstance(opps, list):
                valid = [o for o in opps if o.get("titre") and len(str(o["titre"])) >= 10]
                logger.info("  Gemini → %d opportunité(s) [%s]", len(valid), source_name[:40])
                return valid
            return []

        except json.JSONDecodeError as e:
            logger.warning("Gemini JSON parse error for %s: %s", source_url[:60], e)
            return []
        except (KeyError, IndexError) as e:
            logger.warning("Gemini response format error for %s: %s", source_url[:60], e)
            return []
        except requests.RequestException as e:
            logger.warning("Gemini request error (attempt %d) for %s: %s",
                           attempt + 1, source_url[:60], e)
            if attempt < 3:
                time.sleep(10)

    logger.error("Gemini failed after 4 attempts for %s", source_url[:60])
    return []
