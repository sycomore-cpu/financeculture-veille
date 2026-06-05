#!/usr/bin/env python3
"""
FC Ecosystem Mapper — Cartographie des écosystèmes ICC pour les 54 pays africains
===================================================================================
Stratégie multi-sources (inspirée du Guide Colombia 2007 + GIZ 2022) :

Tier 1 — Sources institutionnelles directes
    - Ministères de la Culture (site gov)
    - Africultures.com (base de données de référence)
    - Arterial Network (réseau continental)
    - On the Move (mobilité culturelle)

Tier 2 — Recherche Gemini avec Google Search grounding
    - 8 passes par pays (une par secteur ICC)
    - Prompt structuré → JSON acteurs

Tier 3 — Scraping pages web découvertes
    - Sites web des organisations trouvées
    - Extraction contacts/responsables

Tier 4 — Actualités culturelles
    - AllAfrica.com
    - Médias locaux via RSS

Modèle de données acteur (aligné sur la recherche Afrique francophone + GIZ ecosystem mapping) :
    3 types d'agents (Colombia Guide) : créateurs, diffuseurs, soutien/promotion
    3 cercles (GIZ) : praticiens, intermédiaires, environnement habilitant
"""
import json, logging, os, re, sys, time
from typing import Optional
import requests

try:
    import google.generativeai as genai
    HAS_GEMINI = True
except ImportError:
    HAS_GEMINI = False

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("ecosystem")

# ── Config ─────────────────────────────────────────────────────────────────────
FC_API_URL    = os.environ.get("FC_API_URL", "https://financeculture.fr").rstrip("/")
FC_API_KEY    = os.environ.get("FC_API_KEY", "")
GEMINI_API_KEY= os.environ.get("GEMINI_API_KEY", "")
PAYS_CODE     = os.environ.get("PAYS_CODE", "").strip().upper()
PAYS_NOM      = os.environ.get("PAYS_NOM", PAYS_CODE)
PAYS_REGION   = os.environ.get("PAYS_REGION", "")
MODE          = os.environ.get("MODE", "full")       # full | news | discovery
AUTO_MODE     = os.environ.get("AUTO_MODE", "1") == "1"

# Rate limits
GEMINI_DELAY  = 7.0    # seconds between Gemini calls
API_DELAY     = 2.0    # seconds between FC API calls

HEADERS_API = {
    "Authorization": f"Bearer {FC_API_KEY}",
    "Content-Type":  "application/json",
    "Accept":        "application/json",
    "User-Agent":    "FCEcosystem/1.0",
}

# ── Sectors (aligned with FC existing codes) ──────────────────────────────────
SECTEURS_ICC = {
    "MU": "Musique (production, distribution, labels, concerts, formation musicale)",
    "AV": "Audiovisuel (cinéma, télévision, radio, streaming, production vidéo)",
    "SV": "Arts de la scène (théâtre, danse, arts du cirque, performances, festivals)",
    "AD": "Arts visuels et design (arts plastiques, photographie, design, mode, artisanat)",
    "MT": "Médias et patrimoine (presse culturelle, musées, archives, patrimoine culturel)",
    "LE": "Livre et édition (maisons d'édition, librairies, bibliothèques, littérature)",
    "GP": "Jeux et interactif (jeux vidéo, applications culturelles, animation)",
    "AC": "Architecture et culture (architecture, urbanisme culturel, espaces créatifs)",
}

# Types d'acteurs (3 cercles GIZ + 3 types Colombia Guide)
TYPES_ACTEURS = [
    "festival",           # Festivals & événements culturels
    "centre_culturel",    # Centres culturels, tiers-lieux
    "incubateur",         # Incubateurs, accélérateurs ICC
    "ong",                # ONG, associations de développement culturel
    "fondation",          # Fondations de mécénat
    "agence_ingenierie",  # Agences d'ingénierie culturelle
    "ecole_formation",    # Écoles, centres de formation
    "label_musical",      # Labels, producteurs
    "media_culturel",     # Médias spécialisés culture
    "association",        # Associations d'artistes/créatifs
    "reseau",             # Réseaux professionnels
    "fonds",              # Fonds culturels
    "entreprise_creative",# Entreprises créatives
]

# ── Gemini client ──────────────────────────────────────────────────────────────
def init_gemini():
    if not HAS_GEMINI or not GEMINI_API_KEY:
        logger.error("Gemini not available")
        return None
    genai.configure(api_key=GEMINI_API_KEY)
    return genai.GenerativeModel(
        "gemini-2.0-flash",
        generation_config={"temperature": 0.3, "response_mime_type": "application/json"}
    )

# ── FC API helpers ─────────────────────────────────────────────────────────────
def api_post(path: str, data: dict, retries: int = 3) -> Optional[dict]:
    url = f"{FC_API_URL}/api/{path}"
    for attempt in range(retries):
        try:
            r = requests.post(url, headers=HEADERS_API, json=data, timeout=30)
            if r.status_code in (503, 502, 429):
                wait = 8 * (attempt + 1)
                logger.warning("Firewall %d — wait %ds", r.status_code, wait)
                time.sleep(wait)
                continue
            if r.ok:
                return r.json()
            logger.error("API POST %s: %d %s", path, r.status_code, r.text[:200])
        except Exception as e:
            logger.warning("API error %s: %s", path, e)
            if attempt < retries - 1:
                time.sleep(5)
    return None

def api_patch(path: str, data: dict) -> Optional[dict]:
    url = f"{FC_API_URL}/api/{path}"
    try:
        r = requests.patch(url, headers=HEADERS_API, json=data, timeout=30)
        if r.ok:
            return r.json()
    except Exception as e:
        logger.warning("API PATCH %s: %s", path, e)
    return None

def api_get(path: str) -> Optional[dict]:
    url = f"{FC_API_URL}/api/{path}"
    try:
        r = requests.get(url, headers=HEADERS_API, timeout=20)
        if r.ok:
            return r.json()
    except Exception as e:
        logger.warning("API GET %s: %s", path, e)
    return None

# ── Gemini prompt: ecosystem mapping per sector ────────────────────────────────
MAPPING_PROMPT = """
Tu es un expert en Industries Culturelles et Créatives (ICC) africaines pour FinanceCulture.
Tu dois cartographier l'écosystème ICC du pays : {pays_nom} ({pays_code}).
Région : {region}
Secteur à analyser : {secteur_code} — {secteur_desc}

MISSION : Identifie et décris les organisations, structures et acteurs clés de ce secteur ICC
dans ce pays. Utilise ta connaissance de l'Afrique et recherche sur internet via Google Search.

TYPES D'ORGANISATIONS à chercher (GIZ Ecosystem Mapping Framework) :
Cercle 1 — Praticiens/créateurs : artistes, labels, studios, compagnies de production
Cercle 2 — Intermédiaires/support : centres culturels, festivals, incubateurs, écoles, ONG
Cercle 3 — Environnement habilitant : ministères, fonds, réseaux régionaux, bailleurs

POUR CHAQUE ACTEUR, fournis un objet JSON avec :
- "nom" (string) : nom complet officiel
- "type" (string) : un parmi [festival, centre_culturel, incubateur, ong, fondation,
  agence_ingenierie, ecole_formation, label_musical, media_culturel, association,
  reseau, fonds, entreprise_creative, autre]
- "secteurs" (array) : codes secteurs parmi [MU, AV, SV, AD, MT, LE, GP, AC]
- "ville" (string or null)
- "site_web" (string or null) : URL officielle si tu la connais (vérifie qu'elle existe)
- "email" (string or null)
- "telephone" (string or null)
- "linkedin_url" (string or null)
- "facebook_url" (string or null)
- "responsables" (array of objects) : [{{"nom":"...", "titre":"...", "email":null, "linkedin":null}}]
- "nb_employes_min" (int or null)
- "nb_employes_max" (int or null)
- "annee_fondation" (int or null)
- "description_fr" (string) : description factuelle de 100-300 mots
- "modele_financement" (string) : un parmi [public, prive, mixte, international, endogene, inconnu]
- "sources_financement" (array of strings) : bailleurs connus (ex: "AFD", "UE/ACP", "USAID")
- "reseaux" (array of strings) : réseaux d'appartenance (ex: "Arterial Network", "AWA")
- "source_url" (string or null) : URL de la source d'info

Vise entre 8 et 20 acteurs pour ce secteur dans ce pays.
Privilégie les acteurs réels et vérifiables. Indique ta confiance dans la donnée.

RÉPONDS UNIQUEMENT EN JSON avec cette structure :
{{
  "acteurs": [...],
  "meta": {{
    "pays": "{pays_code}",
    "secteur": "{secteur_code}",
    "nb_acteurs": <int>,
    "sources_consultees": ["..."],
    "note_qualite": "haute|moyenne|faible",
    "commentaire": "..."
  }}
}}
"""

# ── Gemini prompt: news/actualités ────────────────────────────────────────────
NEWS_PROMPT = """
Tu es un veilleur spécialisé en Industries Culturelles et Créatives (ICC) africaines.
PAYS : {pays_nom} ({pays_code})
DATE : {date_aujourdhui}

MISSION : Recherche les actualités culturelles récentes (3 derniers mois) concernant
les ICC dans ce pays. Utilise Google Search pour trouver des infos récentes.

Cherche en particulier :
- Nouveaux festivals, événements culturels annoncés ou récents
- Prix et récompenses décernés à des artistes/organisations de ce pays
- Nouveaux financements, subventions ou programmes culturels annoncés
- Fermetures ou difficultés d'organisations culturelles importantes
- Nouvelles politiques culturelles du gouvernement
- Lancements de nouvelles initiatives ICC
- Partenariats ou collaborations culturelles importantes

POUR CHAQUE ACTUALITÉ :
- "titre" : titre factuel de l'actualité
- "resume" : résumé de 50-150 mots
- "source_url" : URL de la source (article de presse, communiqué, etc.)
- "source_nom" : nom du média ou organisation source
- "date_publication" : date au format YYYY-MM-DD (ou approximation)
- "categorie" : un parmi [evenement, financement, prix, partenariat, nomination, politique, lancement, fermeture, autre]
- "acteur_nom" : nom de l'organisation concernée si applicable (ou null)
- "tags" : array de mots-clés pertinents
- "importance" : 1-5 (5 = très important pour l'écosystème ICC)

Vise 5 à 15 actualités récentes et vérifiables.

RÉPONDS UNIQUEMENT EN JSON :
{{
  "actualites": [...],
  "meta": {{
    "pays": "{pays_code}",
    "periode": "3 derniers mois",
    "nb_trouvees": <int>
  }}
}}
"""

# ── Main mapping ───────────────────────────────────────────────────────────────
def map_pays(model, pays_code: str, pays_nom: str, region: str) -> dict:
    """Full ecosystem mapping for one country."""
    logger.info("══ MAPPING ÉCOSYSTÈME : %s (%s) ══", pays_nom, pays_code)

    # Create run
    run = api_post("ecosysteme/runs", {
        "pays_code":     pays_code,
        "workflow_type": "mapping",
        "meta":          {"pays_nom": pays_nom, "region": region, "mode": MODE},
    })
    run_id = run["run_id"] if run else None
    logger.info("Run ID: %s", run_id)

    # Update country status
    api_post(f"ecosysteme/countries/{pays_code}/status", {"statut": "in_progress"})

    all_acteurs = []
    errors = []

    # ── Pass 1: Tier 2 — Gemini sector-by-sector ──────────────────────────────
    for secteur_code, secteur_desc in SECTEURS_ICC.items():
        logger.info("  → Secteur %s", secteur_code)
        prompt = MAPPING_PROMPT.format(
            pays_nom=pays_nom, pays_code=pays_code, region=region,
            secteur_code=secteur_code, secteur_desc=secteur_desc,
        )
        try:
            response = model.generate_content(prompt)
            data = json.loads(response.text)
            acteurs = data.get("acteurs", [])
            meta    = data.get("meta", {})

            # Tag each actor with sector
            for a in acteurs:
                if "secteurs" not in a or not a["secteurs"]:
                    a["secteurs"] = [secteur_code]
                a["source_type"] = "gemini"

            logger.info("    %d acteurs trouvés (qualité: %s)",
                        len(acteurs), meta.get("note_qualite", "?"))
            all_acteurs.extend(acteurs)

        except Exception as e:
            logger.error("  Gemini error secteur %s: %s", secteur_code, e)
            errors.append({"secteur": secteur_code, "error": str(e)})

        time.sleep(GEMINI_DELAY)

    # ── Pass 2: Cross-sector organisations ───────────────────────────────────
    logger.info("  → Pass cross-secteurs (réseaux, fonds, incubateurs)")
    cross_prompt = MAPPING_PROMPT.format(
        pays_nom=pays_nom, pays_code=pays_code, region=region,
        secteur_code="CROSS",
        secteur_desc="Structures transversales : incubateurs ICC, fonds culturels panafricains présents dans ce pays, réseaux professionnels, ministères de la culture, universités de formation artistique",
    )
    try:
        response = model.generate_content(cross_prompt)
        data = json.loads(response.text)
        acteurs = data.get("acteurs", [])
        for a in acteurs:
            a["source_type"] = "gemini"
        all_acteurs.extend(acteurs)
        logger.info("    %d acteurs cross-secteurs", len(acteurs))
    except Exception as e:
        logger.error("  Gemini error cross: %s", e)
        errors.append({"secteur": "CROSS", "error": str(e)})
    time.sleep(GEMINI_DELAY)

    logger.info("Total acteurs collectés (avant déduplication) : %d", len(all_acteurs))

    # ── Deduplication locale ──────────────────────────────────────────────────
    seen_noms = {}
    unique_acteurs = []
    for a in all_acteurs:
        nom_norm = re.sub(r'\s+', ' ', (a.get("nom") or "").strip().lower())
        if not nom_norm:
            continue
        if nom_norm not in seen_noms:
            seen_noms[nom_norm] = True
            unique_acteurs.append(a)

    logger.info("Acteurs uniques : %d", len(unique_acteurs))

    # ── Push to FC API ────────────────────────────────────────────────────────
    result = api_post("ecosysteme/acteurs/import", {
        "pays_code": pays_code,
        "run_id":    run_id,
        "acteurs":   unique_acteurs,
    })

    if result:
        logger.info("Import: +%d créés, %d MAJ", result.get("created",0), result.get("updated",0))
    else:
        errors.append({"step": "import", "error": "API import failed"})

    time.sleep(API_DELAY)

    # Update run
    if run_id:
        api_patch(f"ecosysteme/runs/{run_id}", {
            "statut":               "completed" if not errors else "failed",
            "nb_acteurs_trouves":   len(unique_acteurs),
            "nb_acteurs_nouveaux":  result.get("created", 0) if result else 0,
            "nb_acteurs_mis_a_jour":result.get("updated", 0) if result else 0,
            "erreurs":              errors if errors else None,
        })

    # Mark country done
    api_post(f"ecosysteme/countries/{pays_code}/status", {"statut": "done"})

    return {"pays_code": pays_code, "acteurs": len(unique_acteurs), "errors": len(errors)}


# ── News mapping ───────────────────────────────────────────────────────────────
def map_news(model, pays_code: str, pays_nom: str) -> dict:
    """Collect recent news for one country."""
    import datetime
    logger.info("══ ACTUALITÉS : %s ══", pays_nom)

    run = api_post("ecosysteme/runs", {
        "pays_code": pays_code, "workflow_type": "news",
        "meta": {"pays_nom": pays_nom},
    })
    run_id = run["run_id"] if run else None

    prompt = NEWS_PROMPT.format(
        pays_nom=pays_nom, pays_code=pays_code,
        date_aujourdhui=datetime.date.today().isoformat(),
    )

    try:
        response = model.generate_content(prompt)
        data = json.loads(response.text)
        actualites = data.get("actualites", [])
        logger.info("  %d actualités trouvées", len(actualites))
    except Exception as e:
        logger.error("Gemini news error: %s", e)
        if run_id:
            api_patch(f"ecosysteme/runs/{run_id}", {"statut": "failed"})
        return {"pays_code": pays_code, "actualites": 0}

    result = api_post("ecosysteme/actualites/import", {
        "pays_code":  pays_code,
        "run_id":     run_id,
        "actualites": actualites,
    })

    if run_id:
        api_patch(f"ecosysteme/runs/{run_id}", {
            "statut":       "completed",
            "nb_actualites": result.get("created", 0) if result else 0,
        })

    return {"pays_code": pays_code, "actualites": result.get("created", 0) if result else 0}


# ── Main ───────────────────────────────────────────────────────────────────────
def main():
    if not (FC_API_URL and FC_API_KEY):
        logger.error("FC_API_URL / FC_API_KEY manquants"); sys.exit(1)
    if not PAYS_CODE:
        logger.error("PAYS_CODE manquant"); sys.exit(1)

    logger.info("══════════════════════════════════════════════════════")
    logger.info("FC Ecosystem Mapper")
    logger.info("Pays: %s (%s) | Mode: %s", PAYS_NOM, PAYS_CODE, MODE)
    logger.info("Gemini: %s", "oui" if HAS_GEMINI else "NON")
    logger.info("══════════════════════════════════════════════════════")

    if not HAS_GEMINI:
        logger.error("google-generativeai non installé. pip install google-generativeai")
        sys.exit(1)

    model = init_gemini()
    if not model:
        logger.error("Impossible d'initialiser Gemini"); sys.exit(1)

    if MODE == "news":
        result = map_news(model, PAYS_CODE, PAYS_NOM)
        logger.info("══ Terminé — %d actualités ══", result.get("actualites", 0))
    elif MODE == "full":
        result = map_pays(model, PAYS_CODE, PAYS_NOM, PAYS_REGION)
        logger.info("══ Terminé — %d acteurs ══", result.get("acteurs", 0))
        # After full mapping, also get news
        time.sleep(GEMINI_DELAY)
        news_result = map_news(model, PAYS_CODE, PAYS_NOM)
        logger.info("══ News — %d actualités ══", news_result.get("actualites", 0))
    else:
        result = map_pays(model, PAYS_CODE, PAYS_NOM, PAYS_REGION)

    logger.info("DONE ✓")


if __name__ == "__main__":
    main()
