#!/usr/bin/env python3
"""
Opportunity Enricher — Goes through active FC opportunities, uses Gemini with
Google Search grounding to find detailed application info, then pushes updates
to the FC API. Opportunities with confidence ≥ 90% are auto-applied to public.
"""
import json, logging, os, re, sys, time
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger("enricher")

FC_API_URL  = os.environ.get("FC_API_URL", "https://financeculture.fr").rstrip("/")
FC_API_KEY  = os.environ.get("FC_API_KEY", "")
GEMINI_KEY  = os.environ.get("GEMINI_API_KEY", "")
GEMINI_URL  = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"

BATCH_SIZE   = int(os.environ.get("BATCH_SIZE", "20"))
FORCE_ALL    = os.environ.get("FORCE_ALL", "0") == "1"
SINGLE_ID    = os.environ.get("OPP_ID", "").strip()
AUTO_THRESHOLD = 90  # ≥ 90 → auto-apply to public fiche

RATE_INTERVAL = 7.0  # seconds between Gemini calls (free tier ≈ 10 RPM)
_last_call_ts = 0.0


def _rate_limit():
    """Throttle Gemini calls to respect free-tier RPM."""
    global _last_call_ts
    elapsed = time.time() - _last_call_ts
    if elapsed < RATE_INTERVAL:
        time.sleep(RATE_INTERVAL - elapsed)
    _last_call_ts = time.time()


# ── Two-step prompts ────────────────────────────────────────────────────────

RESEARCH_PROMPT = """Tu es un expert en financement culturel africain. Tu vas faire une recherche approfondie sur l'opportunité suivante pour en collecter le maximum d'informations utiles à un porteur de projet.

OPPORTUNITÉ À RECHERCHER :
- Titre        : {titre}
- Organisme    : {organisme}
- Type         : {type_opp}
- URL connue   : {url}
- Source       : {source_url}
- Secteurs     : {secteurs}
- Pays cibles  : {pays}

MISSION : effectue des recherches web ciblées en français et en anglais pour identifier :

1. La page officielle de candidature (URL directe)
2. Les conditions d'éligibilité précises (pays, statut juridique, stade du projet, secteurs, âge…)
3. Le montant exact ou la fourchette du financement (avec devise)
4. La deadline ou périodicité (récurrente ? Date exacte ?)
5. La liste complète des documents à fournir (CV, dossier artistique, budget, lettre de motivation, etc.)
6. Les templates ou formulaires à remplir (téléchargeables ? formulaire en ligne ?)
7. Le processus étape par étape (pré-sélection, jury, audition, période de réponse…)
8. Les critères d'évaluation utilisés par le jury
9. Les bénéficiaires des éditions passées (lauréats, projets soutenus)
10. Le contact officiel (email, téléphone, formulaire)
11. La langue de candidature acceptée
12. Le niveau de difficulté du dossier (formulaire simple ? dossier de 30 pages ? audit financier ?)

Vérifie chaque information sur le site officiel de l'organisme et sur les sources institutionnelles. Si tu n'es pas certain d'une donnée, dis-le explicitement.
"""

EXTRACT_PROMPT = """À partir du texte de recherche ci-dessous, produis un objet JSON structuré contenant les informations de l'opportunité.

TEXTE DE RECHERCHE :
---
{research_text}
---

Retourne UNIQUEMENT un objet JSON valide avec exactement cette structure :

{{
  "description_courte":   "1-2 phrases résumant l'opportunité (max 400 caractères)",
  "description_longue":   "Description complète détaillée en 2-4 paragraphes",
  "url":                  "URL de la page officielle de l'opportunité ou null",
  "url_candidature_directe": "URL directe vers le formulaire/dossier ou null",
  "email_contact":        "email officiel ou null",
  "telephone_contact":    "téléphone si trouvé ou null",
  "montant_raw":          "Montant exact tel qu'écrit (ex: 'jusqu'à 25 000 €') ou null",
  "montant_min":          montant_minimum_en_euros_ou_null,
  "montant_max":          montant_maximum_en_euros_ou_null,
  "deadline":             "YYYY-MM-DD si date connue, sinon null",
  "pays_eligibles":       ["Liste des pays/régions éligibles"],
  "stade_requis":         "idee|creation|production|diffusion|tous|null",
  "difficulte":           "faible|moyenne|elevee|tres_elevee",
  "avec_accompagnement":  true_ou_false,
  "prerequis":            "Texte multi-lignes listant les conditions d'éligibilité, une par ligne",
  "documents_requis": [
    {{ "nom": "Nom du document", "description": "Précisions", "obligatoire": true, "format": "PDF/DOC/etc" }}
  ],
  "templates_disponibles": [
    {{ "nom": "Nom du template", "url": "URL si téléchargeable ou null", "description": "À quoi sert ce template" }}
  ],
  "processus_candidature": [
    {{ "etape": 1, "titre": "Inscription en ligne", "description": "Détails", "duree_estimee": "1 semaine ou null" }}
  ],
  "criteres_evaluation": [
    {{ "critere": "Qualité artistique", "ponderation": "30%", "description": "Détails" }}
  ],
  "beneficiaires_passes": [
    {{ "nom": "Nom lauréat", "annee": 2024, "pays": "Sénégal", "projet": "Titre du projet" }}
  ],
  "confidence_score":     0_to_100_entier,
  "sources_verifiees":    ["Liste des URLs principales utilisées pour vérifier"]
}}

RÈGLES STRICTES :
- Si une information n'a pas été clairement trouvée → mets null (pour les champs simples) ou [] (pour les listes).
- confidence_score : commence à 100, retire 10 points par champ majeur manquant (description, url, deadline, montant, documents, processus).
- N'invente jamais de bénéficiaires passés ou de critères d'évaluation. Mieux vaut [] que des données fausses.
- documents_requis : liste exhaustive des pièces du dossier.
- processus_candidature : étapes ordonnées avec durée si connue.

Réponds avec UNIQUEMENT le JSON, sans préambule."""


# ── Gemini call ─────────────────────────────────────────────────────────────

def call_gemini(prompt: str, use_grounding: bool = False) -> str:
    """Call Gemini, with optional Google Search grounding."""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1},
    }
    if use_grounding:
        payload["tools"] = [{"google_search": {}}]

    _rate_limit()

    for attempt in range(3):
        try:
            r = requests.post(GEMINI_URL, params={"key": GEMINI_KEY}, json=payload, timeout=120)
            if r.status_code == 429:
                wait = 30 * (attempt + 1)
                logger.warning("Gemini 429 — wait %ds", wait)
                time.sleep(wait)
                continue
            if r.status_code == 503:
                wait = 20 * (attempt + 1)
                logger.warning("Gemini 503 — wait %ds", wait)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        except requests.RequestException as e:
            logger.warning("Gemini error attempt %d: %s", attempt + 1, e)
            if attempt < 2:
                time.sleep(10)
    return ""


def parse_json(text: str) -> dict:
    """Extract a JSON object from Gemini response."""
    text = re.sub(r"```(?:json)?\s*|\s*```", "", text).strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError as e:
            logger.warning("JSON parse error: %s", e)
    return {}


# ── FC API client ───────────────────────────────────────────────────────────

def fetch_opportunities_to_enrich() -> list:
    """Fetch list of opportunities needing enrichment from FC API."""
    if SINGLE_ID:
        # Single-shot mode (admin triggered for one specific opp)
        r = requests.get(
            f"{FC_API_URL}/api/opportunites/sync",
            headers={"Authorization": f"Bearer {FC_API_KEY}", "Accept": "application/json"},
            timeout=20,
        )
        if not r.ok:
            return []
        all_opps = r.json().get("data", [])
        match = next((o for o in all_opps if str(o.get("id")) == SINGLE_ID), None)
        return [match] if match else []

    try:
        r = requests.get(
            f"{FC_API_URL}/api/opportunites/actives",
            headers={"Authorization": f"Bearer {FC_API_KEY}", "Accept": "application/json"},
            params={"limit": BATCH_SIZE, "force": "1" if FORCE_ALL else "0"},
            timeout=30,
        )
        if r.ok:
            return r.json().get("data", [])
    except Exception as e:
        logger.error("Failed to fetch opportunities: %s", e)
    return []


def push_enrichment(opp_id: int, payload: dict, score: int) -> bool:
    """Send enriched data back to FC API."""
    body = {**payload, "enrichi_score": score, "apply_to_fiche": score >= AUTO_THRESHOLD}
    try:
        r = requests.post(
            f"{FC_API_URL}/api/opportunites/{opp_id}/enrich",
            headers={
                "Authorization": f"Bearer {FC_API_KEY}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            json=body,
            timeout=30,
        )
        if not r.ok:
            logger.warning("Enrich PUT non-OK for %d: %d %s", opp_id, r.status_code, r.text[:200])
        return r.ok
    except Exception as e:
        logger.warning("Enrich push error for %d: %s", opp_id, e)
        return False


# ── Pipeline per opportunity ────────────────────────────────────────────────

def enrich_one(opp: dict) -> dict:
    """Run two-step enrichment on one opportunity. Returns stats."""
    opp_id = opp.get("id")
    titre  = opp.get("titre", "")
    org    = opp.get("organisme", "")
    logger.info("▶ #%s %s — %s", opp_id, titre[:60], org[:40])

    research_prompt = RESEARCH_PROMPT.format(
        titre=titre, organisme=org or "—",
        type_opp=opp.get("type") or "—",
        url=opp.get("url") or "—",
        source_url=opp.get("source_url") or "—",
        secteurs=", ".join(opp.get("secteurs", []) or []),
        pays=", ".join(opp.get("pays_eligibles", []) or []) or "Afrique",
    )

    # Step 1 — research with grounding
    research_text = call_gemini(research_prompt, use_grounding=True)
    if not research_text:
        logger.warning("  Empty research for #%s", opp_id)
        push_enrichment(opp_id, {"enrichi_status": "failed"}, 0)
        return {"id": opp_id, "ok": False, "score": 0}

    # Step 2 — structured extraction
    time.sleep(2)
    extract_text = call_gemini(
        EXTRACT_PROMPT.format(research_text=research_text[:18000]),
        use_grounding=False,
    )
    data = parse_json(extract_text)
    if not data:
        logger.warning("  Empty JSON for #%s", opp_id)
        push_enrichment(opp_id, {"enrichi_status": "failed"}, 0)
        return {"id": opp_id, "ok": False, "score": 0}

    score = int(data.get("confidence_score", 0) or 0)

    # Clean up the payload
    payload = {k: v for k, v in data.items() if k != "sources_verifiees"}

    # Sanitize deadline format
    if payload.get("deadline"):
        try:
            from datetime import datetime
            datetime.strptime(payload["deadline"], "%Y-%m-%d")
        except (ValueError, TypeError):
            payload["deadline"] = None

    # Sanitize numeric fields
    for k in ("montant_min", "montant_max"):
        if payload.get(k) is not None:
            try:
                payload[k] = float(payload[k])
            except (ValueError, TypeError):
                payload[k] = None

    success = push_enrichment(opp_id, payload, score)

    auto = score >= AUTO_THRESHOLD
    logger.info("  → score %d/100 · %s · %s",
                score,
                "✓ auto-applied" if auto else "manual review",
                "saved" if success else "failed to save")

    return {"id": opp_id, "ok": success, "score": score, "auto_applied": auto}


# ── Main ────────────────────────────────────────────────────────────────────

def main():
    if not (FC_API_URL and FC_API_KEY and GEMINI_KEY):
        logger.error("Missing env vars: FC_API_URL / FC_API_KEY / GEMINI_API_KEY")
        sys.exit(1)

    logger.info("═══════════════════════════════════════════════")
    logger.info("FC Opportunity Enricher")
    logger.info("Mode: %s | Batch: %d | Force: %s",
                f"single-id={SINGLE_ID}" if SINGLE_ID else "batch",
                BATCH_SIZE, FORCE_ALL)
    logger.info("═══════════════════════════════════════════════")

    opps = fetch_opportunities_to_enrich()
    logger.info("Fetched %d opportunit(y/ies) to process", len(opps))

    if not opps:
        logger.info("Nothing to do.")
        return

    results = []
    for opp in opps:
        try:
            r = enrich_one(opp)
            results.append(r)
        except Exception as e:
            logger.error("Error on #%s: %s", opp.get("id"), e)
            results.append({"id": opp.get("id"), "ok": False, "score": 0})

    total = len(results)
    auto  = sum(1 for r in results if r.get("auto_applied"))
    ok    = sum(1 for r in results if r.get("ok"))
    avg   = sum(r["score"] for r in results) / max(total, 1)

    logger.info("═══════════════════════════════════════════════")
    logger.info("Summary : %d processed | %d saved | %d auto-applied | avg score %.0f",
                total, ok, auto, avg)


if __name__ == "__main__":
    main()
