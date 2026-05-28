"""
Extractor: uses Gemini to extract structured opportunities from page text.
Replaces the rule-based enricher.py.
"""
import json
import logging
import os
import re
import time
import requests

logger = logging.getLogger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"

SYSTEM_PROMPT = (
    "Tu es un expert en financement culturel en Afrique francophone. "
    "Tu identifies et structures les opportunités de financement pour créateurs culturels africains."
)

EXTRACTION_PROMPT = """Analyse cette page web et extrait TOUTES les opportunités de financement culturel actives.

URL : {url}
Organisme : {source_name}

CONTENU DE LA PAGE :
---
{content}
---

INSTRUCTIONS STRICTES :
1. Extrais UNIQUEMENT les vraies opportunités : appels à projets, subventions, bourses, résidences artistiques, prix, programmes d'accompagnement avec financement.
2. IGNORE totalement : menus de navigation, descriptions génériques de l'organisme, projets clôturés, actualités sans lien avec un financement ouvert.
3. Si la page ne contient aucune opportunité active clairement identifiable, retourne [].
4. Pour chaque opportunité, extrais uniquement ce qui est explicitement écrit dans la page.

Pour chaque opportunité, retourne un objet JSON avec ces champs :
{{
  "titre": "Nom exact de l'appel ou de la bourse (obligatoire, ne doit pas être un titre de page générique)",
  "organisme": "Nom de l'organisme qui finance",
  "type": "Un parmi : subvention | bourse | prix | appel_projets | residence | formation | microcredit | autre",
  "description": "2 à 4 phrases claires : ce que finance l'opportunité, pour qui, les objectifs. Inclure les critères d'éligibilité clés.",
  "secteurs": ["Liste parmi : musique | audiovisuel | arts_vivants | arts_visuels | litterature | patrimoine | numerique | artisanat | mode | diversifie"],
  "pays_eligibles": ["Ex: \"Sénégal\", \"Afrique subsaharienne\", \"International\". Vide si non précisé."],
  "stade_requis": "idee | creation | production | diffusion — ou null si non précisé",
  "difficulte": "faible (formulaire simple) | moyenne | elevee (dossier complet) | tres_elevee (audit financier, garanties)",
  "montant_raw": "Montant exact tel qu'écrit (ex : \"10 000 €\", \"jusqu'à $50 000\"), ou null",
  "deadline": "Date limite YYYY-MM-DD, ou null",
  "url_candidature": "URL directe pour candidater si mentionnée, sinon null",
  "confidence_score": "Entier 0-100 : commence à 100, -15 par champ clé manquant parmi titre/description/deadline/montant"
}}

Réponds UNIQUEMENT avec un tableau JSON valide.
Aucune opportunité trouvée : []"""

CULTURE_SIGNALS = [
    'appel', 'bourse', 'subvention', 'grant', 'financement', 'candidature',
    'culture', 'artiste', 'créateur', 'résidence', 'residency', 'award',
    'funding', 'fellowship', 'prix', 'programme', 'appui', 'call for',
]


def is_relevant_page(text: str) -> bool:
    """Quick pre-filter: skip pages clearly unrelated to funding."""
    text_lower = text.lower()
    return sum(1 for kw in CULTURE_SIGNALS if kw in text_lower) >= 2


def extract(text: str, source_url: str, source_name: str, api_key: str,
            max_chars: int = 14000) -> list:
    """
    Send page text to Gemini and return list of extracted opportunity dicts.
    Returns [] on failure or irrelevant page.
    """
    if not text or len(text.strip()) < 150:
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
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }

    for attempt in range(3):
        try:
            resp = requests.post(
                GEMINI_URL,
                params={"key": api_key},
                json=payload,
                timeout=45,
            )

            if resp.status_code == 429:
                wait = 30 * (attempt + 1)
                logger.warning("Gemini rate limit — attente %ds", wait)
                time.sleep(wait)
                continue

            resp.raise_for_status()
            data = resp.json()
            raw = data["candidates"][0]["content"]["parts"][0]["text"]
            raw = re.sub(r"```json\s*|\s*```", "", raw).strip()
            opps = json.loads(raw)
            if isinstance(opps, list):
                # Basic validation: keep only entries with a real title
                opps = [o for o in opps if o.get("titre") and len(str(o["titre"])) > 8]
                return opps
            return []

        except json.JSONDecodeError as e:
            logger.warning("Gemini JSON parse error for %s: %s", source_url, e)
            return []
        except (KeyError, IndexError) as e:
            logger.warning("Gemini response format error for %s: %s", source_url, e)
            return []
        except requests.RequestException as e:
            logger.warning("Gemini request error (attempt %d) for %s: %s",
                           attempt + 1, source_url, e)
            if attempt < 2:
                time.sleep(5 * (attempt + 1))

    return []
