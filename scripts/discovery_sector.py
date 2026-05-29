#!/usr/bin/env python3
"""
FC Discovery Sector — Recherche profonde par secteur ICC via Gemini + Google Search.
Déclenché depuis l'admin ou via GitHub Actions workflow_dispatch.
"""
import json, logging, os, re, sys, time
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("discovery_sector")

GEMINI_URL  = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
FC_API_URL  = os.environ.get("FC_API_URL", "").rstrip("/")
FC_API_KEY  = os.environ.get("FC_API_KEY", "")
GEMINI_KEY  = os.environ.get("GEMINI_API_KEY", "")

SECTEURS = {
    "MU": "Musique & Audio — Musique enregistrée, live, streaming, podcast, radio, production sonore, droits musicaux, labels",
    "AV": "Audiovisuel & Cinéma — Film, série, documentaire, animation, jeu vidéo, VR/AR, production TV, distribution",
    "SV": "Arts vivants & Spectacle — Théâtre, danse, cirque, festivals, événements, concerts, performance, arts de rue",
    "AD": "Arts visuels & Design — Peinture, sculpture, photographie, illustration, design graphique, NFT, galeries, art numérique",
    "MT": "Mode, Textile & Artisanat — Couture, prêt-à-porter, tissu traditionnel, bijoux, maroquinerie, artisanat d'art, design objet",
    "LE": "Livre, Édition & Médias — Littérature, BD, presse, podcasts éditoriaux, blogs professionnels, droits d'auteur, traduction",
    "GP": "Gastronomie & Patrimoine — Cuisine traditionnelle, restauration culturelle, boissons, savoir-faire culinaire, tourisme culturel, patrimoine immatériel",
    "AC": "Architecture & Cadre de vie — Architecture culturelle, design d'intérieur, tiers-lieux culturels, muséographie, urbanisme créatif, patrimoine bâti",
}

RESEARCH_PROMPT = """Tu es un expert en financement des industries culturelles et créatives (ICC) en Afrique et dans la diaspora africaine. Je développe une plateforme (FinanceCulture) qui référence les opportunités de financement et de développement encore ouvertes pour les porteurs de projets ICC africains.

SECTEUR CIBLE : {secteur_nom}
CODE SECTEUR : {secteur_code}

MISSION : Fais une recherche exhaustive sur internet et produis une liste structurée d'au minimum 30 opportunités pertinentes pour ce secteur. Couvre obligatoirement :

─── TYPES D'OPPORTUNITÉS ───
Priorité 1 — Financements directs (vise 18 minimum) :
• Subventions et bourses institutionnelles (OIF, AFD, Institut Français, Union Européenne, BAD, UNESCO, Afreximbank, Prince Claus Fund, Africa No Filter, Pro Helvetia, HIVOS, British Council, Goethe Institut)
• Fonds nationaux dédiés (FOPICA Sénégal, FONAC Côte d'Ivoire, CCM Maroc, équivalents)
• Prix avec dotation financière
• Programmes de résidence avec bourse
• Mécanismes de garantie et prêts dédiés ICC (CREA Fund, Proparco, ARIZ, FONSIS, FONGIP)
• Crowdfunding et plateformes dédiées (Ulule, KissKissBankBank, GoFundMe Africa)
• Investisseurs privés et fonds d'impact culturel, établissements bancaires, microfinance

Priorité 2 — Opportunités non financières stratégiques (vise 12 minimum) :
• Résidences artistiques sans bourse (hébergement, studio, mentorat)
• Programmes d'accélération et d'incubation
• Concours et appels à projets avec visibilité/diffusion
• Marchés et plateformes de pitch (MASA, MICA, Durban FilmMart, FESPACO, etc.)
• Formations certifiantes gratuites ou subventionnées
• Partenariats diaspora (associations, fondations)

Deadline obligatoire : opportunités encore ouvertes ou dont la deadline est après mai 2026.

─── COUVERTURE GÉOGRAPHIQUE OBLIGATOIRE ───
• Afrique de l'Ouest (Sénégal, Côte d'Ivoire, Ghana, Nigeria, Mali, Burkina Faso, Guinée, Togo, Bénin, Cameroun)
• Afrique Centrale (Cameroun, RDC, Congo, Gabon, Tchad)
• Afrique de l'Est (Kenya, Éthiopie, Tanzanie, Rwanda, Ouganda)
• Afrique du Nord (Maroc, Tunisie, Algérie, Égypte)
• Afrique Australe (Afrique du Sud, Zimbabwe, Mozambique)
• Diaspora africaine en Europe (France, Belgique, Suisse, Royaume-Uni)
• Diaspora africaine en Amérique du Nord (Canada, États-Unis)
• Opportunités panafricaines et internationales

─── LANGUES ───
Cherche en français ET en anglais. Inclus des opportunités anglophones accessibles aux francophones.

─── CRITÈRES DE QUALITÉ ───
• Vérifie que chaque opportunité existe réellement et est active en 2026
• Donne la priorité aux opportunités avec deadline dans les 12 prochains mois
• N'invente aucun montant — mets "Non communiqué" si non trouvé
• Indique "Active 2026" ou "À vérifier" pour chaque opportunité
"""

PARSE_PROMPT = """À partir du texte de recherche sur les opportunités de financement ICC ci-dessous, extrais TOUTES les opportunités trouvées et structure-les en JSON.

CODE SECTEUR PAR DÉFAUT : {secteur_code}

TEXTE DE RECHERCHE :
---
{research_text}
---

Pour chaque opportunité identifiée, retourne un objet JSON :
{{
  "titre": "Titre exact de l'opportunité",
  "organisme": "Nom complet de l'organisme bailleur",
  "type": "subvention|bourse|residence|prix|pret|programme|appel_projet|accelerateur|marche|autre",
  "secteurs": ["{secteur_code}"],
  "pays_eligibles": ["pays ou régions éligibles"],
  "langue": "FR|EN|FR+EN",
  "montant_raw": "montant exact ou Variable ou Non communiqué",
  "deadline": "YYYY-MM-DD ou null",
  "stade_requis": "tous|idee|creation|production|diffusion",
  "difficulte": "faible|moyenne|elevee|tres_elevee",
  "url": "https://url-officielle.com",
  "email_contact": "email ou null",
  "description_courte": "2-3 phrases décrivant l'opportunité, pour qui, objectifs",
  "prerequis": ["condition 1", "condition 2", "condition 3"],
  "avec_accompagnement": false,
  "note_interne": "Conseil, fréquence récurrente, ou particularité importante",
  "confidence_score": 70,
  "statut_activite": "Active 2026|À vérifier"
}}

Réponds UNIQUEMENT avec un tableau JSON valide. Si insuffisant : []
"""


def call_gemini(prompt: str, use_grounding: bool = False, api_key: str = "") -> str:
    """Call Gemini API, return text output."""
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1},
    }
    if use_grounding:
        payload["tools"] = [{"google_search": {}}]

    for attempt in range(3):
        try:
            resp = requests.post(
                GEMINI_URL, params={"key": api_key},
                json=payload, timeout=120,
            )
            if resp.status_code == 429:
                wait = 30 * (attempt + 1)
                logger.warning("Rate limit — wait %ds", wait)
                time.sleep(wait)
                continue
            if resp.status_code == 503:
                wait = 20 * (attempt + 1)
                logger.warning("503 high demand — wait %ds", wait)
                time.sleep(wait)
                continue
            resp.raise_for_status()
            data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except requests.RequestException as e:
            logger.warning("Gemini error attempt %d: %s", attempt + 1, e)
            if attempt < 2:
                time.sleep(10)
    return ""


def parse_json(text: str) -> list:
    """Extract JSON array from Gemini text output."""
    text = re.sub(r"```(?:json)?\s*|\s*```", "", text).strip()
    m = re.search(r'\[.*\]', text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    return []


def import_opportunity(opp: dict) -> bool:
    """Import one opportunity via the FC API."""
    payload = {
        "titre":            opp.get("titre", ""),
        "organisme":        opp.get("organisme"),
        "type":             opp.get("type"),
        "description":      opp.get("description_courte", ""),
        "secteurs":         opp.get("secteurs", []),
        "pays_eligibles":   opp.get("pays_eligibles", []),
        "stade_requis":     opp.get("stade_requis"),
        "difficulte":       opp.get("difficulte", "moyenne"),
        "montant_raw":      opp.get("montant_raw"),
        "deadline":         opp.get("deadline"),
        "lien_externe":     opp.get("url"),
        "source_url":       opp.get("url"),
        "confidence_score": int(opp.get("confidence_score", 60)),
        "statut":           "pending",   # always pending — admin validates
    }
    try:
        r = requests.post(
            f"{FC_API_URL}/api/opportunites/import",
            headers={"Authorization": f"Bearer {FC_API_KEY}", "Accept": "application/json"},
            json=payload,
            timeout=30,
        )
        return r.ok
    except Exception as e:
        logger.warning("Import error: %s", e)
        return False


def run_sector(code: str) -> dict:
    nom = SECTEURS.get(code, code)
    logger.info("=== Découverte secteur %s — %s ===", code, nom.split("—")[0].strip())

    # Step 1: deep research with Google Search grounding
    logger.info("Step 1: Recherche avec grounding Google...")
    research_prompt = RESEARCH_PROMPT.format(secteur_code=code, secteur_nom=nom)
    research_text = call_gemini(research_prompt, use_grounding=True, api_key=GEMINI_KEY)
    if not research_text:
        logger.error("Recherche vide pour %s", code)
        return {"code": code, "found": 0, "imported": 0, "errors": 1}
    logger.info("  → %d chars de texte de recherche récupérés", len(research_text))

    time.sleep(7)  # rate limit between calls

    # Step 2: parse research text into structured JSON
    logger.info("Step 2: Structuration JSON...")
    parse_text = call_gemini(
        PARSE_PROMPT.format(secteur_code=code, research_text=research_text[:20000]),
        use_grounding=False,
        api_key=GEMINI_KEY,
    )
    opps = parse_json(parse_text)
    logger.info("  → %d opportunité(s) extraite(s)", len(opps))

    # Step 3: import
    imported, errors = 0, 0
    for opp in opps:
        titre = opp.get("titre", "")
        if not titre or len(titre) < 8:
            continue
        if import_opportunity(opp):
            imported += 1
            logger.info("  ✓ %s", titre[:65])
        else:
            errors += 1
        time.sleep(0.5)

    logger.info("  Résultat: %d importées, %d erreurs", imported, errors)
    return {"code": code, "found": len(opps), "imported": imported, "errors": errors}


def main():
    code = os.environ.get("SECTEUR_CODE", "").upper()
    if not code or code not in SECTEURS and code != "ALL":
        logger.error("SECTEUR_CODE manquant. Valeurs valides: %s ALL", " ".join(SECTEURS))
        sys.exit(1)

    if not GEMINI_KEY:
        logger.error("GEMINI_API_KEY manquant")
        sys.exit(1)

    codes = list(SECTEURS.keys()) if code == "ALL" else [code]
    results = []

    for c in codes:
        try:
            r = run_sector(c)
            results.append(r)
        except Exception as e:
            logger.error("Erreur secteur %s: %s", c, e)
            results.append({"code": c, "found": 0, "imported": 0, "errors": 1})
        if len(codes) > 1:
            time.sleep(10)  # pause between sectors

    total_imported = sum(r["imported"] for r in results)
    total_found    = sum(r["found"]    for r in results)
    logger.info("=== Total: %d trouvées / %d importées ===", total_found, total_imported)

    sys.exit(0 if all(r["errors"] == 0 for r in results) else 1)


if __name__ == "__main__":
    main()
