#!/usr/bin/env python3
"""
FC Ecosystem Mapper — Cartographie des écosystèmes ICC pour les 54 pays africains
===================================================================================
IA: Grok 4 (xAI, prioritaire) → Gemini 2.0 Flash (backup)

Stratégie multi-sources (GIZ Ecosystem Mapping 2022 + Colombia Guide 2007) :
  Tier 1 — Gemini/Grok avec Google Search grounding (8 passes sectorielles + 1 cross)
  Tier 2 — Actualités culturelles récentes (AllAfrica, médias locaux)
"""
import json, logging, os, re, sys, time
from typing import Optional
import requests

# ── IA providers ───────────────────────────────────────────────────────────────
XAI_API_KEY    = os.environ.get("XAI_API_KEY", "")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

try:
    from openai import OpenAI as _OpenAI
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

try:
    import google.generativeai as genai
    HAS_GEMINI = True
except ImportError:
    HAS_GEMINI = False

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ecosystem")

# ── Config ─────────────────────────────────────────────────────────────────────
FC_API_URL  = os.environ.get("FC_API_URL", "https://financeculture.fr").rstrip("/")
FC_API_KEY  = os.environ.get("FC_API_KEY", "")
PAYS_CODE   = os.environ.get("PAYS_CODE", "").strip().upper()
PAYS_NOM    = os.environ.get("PAYS_NOM", PAYS_CODE)
PAYS_REGION = os.environ.get("PAYS_REGION", "")
MODE        = os.environ.get("MODE", "full")
AUTO_MODE   = os.environ.get("AUTO_MODE", "1") == "1"

GROK_DELAY   = 4.0
GEMINI_DELAY = 7.0
API_DELAY    = 2.0

HEADERS_API = {
    "Authorization": f"Bearer {FC_API_KEY}",
    "Content-Type":  "application/json",
    "Accept":        "application/json",
    "User-Agent":    "FCEcosystem/1.0",
}

# ── Sectors ────────────────────────────────────────────────────────────────────
SECTEURS_ICC = {
    "MU": "Musique (production, labels, concerts, streaming, formation musicale)",
    "AV": "Audiovisuel (cinéma, télévision, radio, production vidéo, streaming)",
    "SV": "Arts de la scène (théâtre, danse, arts du cirque, performances, festivals)",
    "AD": "Arts visuels et design (arts plastiques, photographie, design, mode, artisanat)",
    "MT": "Médias et patrimoine (presse culturelle, musées, archives, patrimoine)",
    "LE": "Livre et édition (maisons d'édition, librairies, bibliothèques, littérature)",
    "GP": "Jeux et interactif (jeux vidéo, applications culturelles, animation 3D)",
    "AC": "Architecture et espaces créatifs (architecture, tiers-lieux, espaces culturels)",
}

# ── AI client factory ──────────────────────────────────────────────────────────
class AIClient:
    """Grok (xAI) primary, Gemini fallback."""

    def __init__(self):
        self.grok_client = None
        self.gemini_model = None

        # Init Grok
        if HAS_OPENAI and XAI_API_KEY:
            self.grok_client = _OpenAI(
                api_key=XAI_API_KEY,
                base_url="https://api.x.ai/v1",
            )
            logger.info("IA: Grok (xAI) disponible — prioritaire")

        # Init Gemini fallback
        if HAS_GEMINI and GEMINI_API_KEY:
            genai.configure(api_key=GEMINI_API_KEY)
            self.gemini_model = genai.GenerativeModel(
                "gemini-2.0-flash",
                generation_config={"temperature": 0.3, "response_mime_type": "application/json"}
            )
            logger.info("IA: Gemini disponible — backup")

        if not self.grok_client and not self.gemini_model:
            raise RuntimeError("Aucun fournisseur IA disponible (XAI_API_KEY ou GEMINI_API_KEY requis)")

    def generate(self, prompt: str, delay_after: float = None) -> Optional[str]:
        """Call Grok first, fall back to Gemini on error."""
        # ── Try Grok ──────────────────────────────────────────────────────────
        if self.grok_client:
            try:
                response = self.grok_client.chat.completions.create(
                    model="grok-4-fast",
                    messages=[
                        {"role": "system", "content": "Tu es un expert en ICC africaines. Réponds uniquement en JSON valide."},
                        {"role": "user",   "content": prompt},
                    ],
                    temperature=0.3,
                    response_format={"type": "json_object"},
                )
                text = response.choices[0].message.content
                time.sleep(delay_after or GROK_DELAY)
                return text
            except Exception as e:
                logger.warning("Grok error: %s — switching to Gemini", e)
                time.sleep(2)

        # ── Fall back to Gemini ────────────────────────────────────────────────
        if self.gemini_model:
            try:
                resp = self.gemini_model.generate_content(prompt)
                time.sleep(delay_after or GEMINI_DELAY)
                return resp.text
            except Exception as e:
                logger.error("Gemini also failed: %s", e)

        return None


# ── FC API ─────────────────────────────────────────────────────────────────────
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
            logger.error("API %s: %d %s", path, r.status_code, r.text[:200])
        except Exception as e:
            logger.warning("API error: %s", e)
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
        logger.warning("PATCH error: %s", e)
    return None


# ── Prompts ────────────────────────────────────────────────────────────────────
MAPPING_PROMPT = """
Tu es un expert senior en Industries Culturelles et Créatives (ICC) africaines pour FinanceCulture.

PAYS : {pays_nom} ({pays_code}) | RÉGION : {region}
SECTEUR : {secteur_code} — {secteur_desc}

MISSION : Cartographie les organisations et acteurs clés de ce secteur ICC dans ce pays.
Utilise tes connaissances approfondies de l'Afrique et recherche les infos disponibles.

CADRE MÉTHODOLOGIQUE (GIZ 2022 + Colombia Guide 2007) :
- Cercle 1 (praticiens/créateurs) : artistes, labels, studios, compagnies de prod.
- Cercle 2 (intermédiaires) : centres culturels, festivals, incubateurs, écoles, ONG
- Cercle 3 (environnement habilitant) : fonds, réseaux régionaux, instituts, ministères

Pour chaque acteur, fournis un objet JSON :
- "nom" : nom complet officiel de l'organisation
- "type" : un parmi [festival, centre_culturel, incubateur, ong, fondation, agence_ingenierie, ecole_formation, label_musical, media_culturel, association, reseau, fonds, entreprise_creative, autre]
- "secteurs" : codes parmi [MU, AV, SV, AD, MT, LE, GP, AC]
- "ville" : ville principale ou null
- "site_web" : URL officielle vérifiée ou null
- "email" : email de contact ou null
- "telephone" : numéro ou null
- "linkedin_url" : URL LinkedIn ou null
- "facebook_url" : URL Facebook ou null
- "responsables" : [{{"nom":"...", "titre":"...", "email":null, "linkedin":null}}]
- "nb_employes_min" : int ou null
- "nb_employes_max" : int ou null
- "annee_fondation" : int ou null
- "description_fr" : description factuelle 100-300 mots
- "modele_financement" : un parmi [public, prive, mixte, international, endogene, inconnu]
- "sources_financement" : ["AFD", "UE/ACP", etc.] ou []
- "reseaux" : ["Arterial Network", "AWA", etc.] ou []
- "source_url" : URL source de l'information ou null
- "source_type" : "grok" ou "gemini"

Vise 8-20 acteurs réels et vérifiables pour ce secteur dans ce pays.

RÉPONDS EN JSON :
{{"acteurs": [...], "meta": {{"secteur": "{secteur_code}", "nb_acteurs": 0, "note_qualite": "haute|moyenne|faible", "commentaire": "..."}}}}
"""

NEWS_PROMPT = """
Tu es un veilleur spécialisé ICC africaines pour FinanceCulture.
PAYS : {pays_nom} ({pays_code}) | DATE : {date}

MISSION : Trouve les actualités culturelles importantes des 3 derniers mois dans ce pays.

Cherche :
- Nouveaux festivals, événements culturels
- Financements ou subventions culturels annoncés
- Prix et récompenses d'artistes/organisations
- Fermetures ou difficultés d'organisations culturelles importantes
- Nouvelles politiques culturelles gouvernementales
- Lancements de nouvelles initiatives ICC
- Partenariats culturels importants

Pour chaque actualité :
- "titre" : titre factuel
- "resume" : 50-150 mots
- "source_url" : URL de la source (article, communiqué)
- "source_nom" : nom du média/organisation
- "date_publication" : YYYY-MM-DD
- "categorie" : un parmi [evenement, financement, prix, partenariat, nomination, politique, lancement, fermeture, autre]
- "acteur_nom" : organisation concernée ou null
- "tags" : ["..."]
- "importance" : 1-5 (5 = très important)

Vise 5-15 actualités récentes et vérifiables.

RÉPONDS EN JSON :
{{"actualites": [...], "meta": {{"pays": "{pays_code}", "nb_trouvees": 0}}}}
"""


# ── Mapping principal ──────────────────────────────────────────────────────────
def map_pays(ai: AIClient, pays_code: str, pays_nom: str, region: str) -> dict:
    logger.info("══ MAPPING ÉCOSYSTÈME : %s (%s) ══", pays_nom, pays_code)

    run = api_post("ecosysteme/runs", {
        "pays_code": pays_code, "workflow_type": "mapping",
        "meta": {"pays_nom": pays_nom, "region": region},
    })
    run_id = run["run_id"] if run else None
    api_post(f"ecosysteme/countries/{pays_code}/status", {"statut": "in_progress"})

    all_acteurs = []
    errors = []

    # 8 passes sectorielles
    for secteur_code, secteur_desc in SECTEURS_ICC.items():
        logger.info("  → Secteur %s", secteur_code)
        prompt = MAPPING_PROMPT.format(
            pays_nom=pays_nom, pays_code=pays_code, region=region,
            secteur_code=secteur_code, secteur_desc=secteur_desc,
        )
        text = ai.generate(prompt)
        if text:
            try:
                data = json.loads(text)
                acteurs = data.get("acteurs", [])
                for a in acteurs:
                    if not a.get("secteurs"):
                        a["secteurs"] = [secteur_code]
                    if "source_type" not in a:
                        a["source_type"] = "grok"
                all_acteurs.extend(acteurs)
                logger.info("    %d acteurs (qualité: %s)", len(acteurs),
                           data.get("meta", {}).get("note_qualite", "?"))
            except json.JSONDecodeError as e:
                logger.error("JSON parse error secteur %s: %s", secteur_code, e)
                errors.append({"secteur": secteur_code, "error": str(e)})
        else:
            errors.append({"secteur": secteur_code, "error": "AI returned None"})

    # 1 pass cross-secteurs (incubateurs, fonds, réseaux, ministères)
    logger.info("  → Pass cross-secteurs")
    cross_prompt = MAPPING_PROMPT.format(
        pays_nom=pays_nom, pays_code=pays_code, region=region,
        secteur_code="CROSS",
        secteur_desc="Structures transversales : incubateurs ICC, fonds culturels, réseaux professionnels, ministères de la culture, universités de formation artistique, instituts étrangers (Institut Français, Goethe Institut, Alliance Française, British Council)",
    )
    text = ai.generate(cross_prompt)
    if text:
        try:
            data = json.loads(text)
            acteurs = data.get("acteurs", [])
            for a in acteurs:
                a.setdefault("source_type", "grok")
            all_acteurs.extend(acteurs)
            logger.info("    %d acteurs cross-secteurs", len(acteurs))
        except Exception as e:
            errors.append({"secteur": "CROSS", "error": str(e)})

    logger.info("Total collecté : %d acteurs (avant déduplication)", len(all_acteurs))

    # Déduplication locale
    seen = {}
    unique = []
    for a in all_acteurs:
        key = re.sub(r'\s+', '', (a.get("nom") or "").lower())
        if key and key not in seen:
            seen[key] = True
            unique.append(a)
    logger.info("Acteurs uniques : %d", len(unique))

    # Push to FC API
    result = api_post("ecosysteme/acteurs/import", {
        "pays_code": pays_code,
        "run_id":    run_id,
        "acteurs":   unique,
    })
    if result:
        logger.info("Import: +%d créés, %d MAJ", result.get("created",0), result.get("updated",0))
    else:
        errors.append({"step": "import", "error": "API failed"})

    time.sleep(API_DELAY)

    if run_id:
        api_patch(f"ecosysteme/runs/{run_id}", {
            "statut":               "completed" if not errors else "failed",
            "nb_acteurs_trouves":   len(unique),
            "nb_acteurs_nouveaux":  result.get("created", 0) if result else 0,
            "nb_acteurs_mis_a_jour":result.get("updated", 0) if result else 0,
            "erreurs":              errors or None,
        })

    api_post(f"ecosysteme/countries/{pays_code}/status", {"statut": "done"})
    return {"pays_code": pays_code, "acteurs": len(unique), "errors": len(errors)}


def map_news(ai: AIClient, pays_code: str, pays_nom: str) -> dict:
    import datetime
    logger.info("══ ACTUALITÉS : %s ══", pays_nom)

    run = api_post("ecosysteme/runs", {
        "pays_code": pays_code, "workflow_type": "news",
        "meta": {"pays_nom": pays_nom},
    })
    run_id = run["run_id"] if run else None

    prompt = NEWS_PROMPT.format(
        pays_nom=pays_nom, pays_code=pays_code,
        date=datetime.date.today().isoformat(),
    )
    text = ai.generate(prompt)
    if not text:
        if run_id:
            api_patch(f"ecosysteme/runs/{run_id}", {"statut": "failed"})
        return {"pays_code": pays_code, "actualites": 0}

    try:
        data = json.loads(text)
        actualites = data.get("actualites", [])
    except Exception as e:
        logger.error("JSON parse news: %s", e)
        if run_id:
            api_patch(f"ecosysteme/runs/{run_id}", {"statut": "failed"})
        return {"pays_code": pays_code, "actualites": 0}

    result = api_post("ecosysteme/actualites/import", {
        "pays_code": pays_code, "run_id": run_id, "actualites": actualites,
    })
    if run_id:
        api_patch(f"ecosysteme/runs/{run_id}", {
            "statut": "completed",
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
    logger.info("Pays  : %s (%s) | Mode: %s", PAYS_NOM, PAYS_CODE, MODE)
    logger.info("Grok  : %s", "oui (prioritaire)" if (HAS_OPENAI and XAI_API_KEY) else "non")
    logger.info("Gemini: %s", "oui (backup)" if (HAS_GEMINI and GEMINI_API_KEY) else "non")
    logger.info("══════════════════════════════════════════════════════")

    ai = AIClient()

    if MODE == "news":
        result = map_news(ai, PAYS_CODE, PAYS_NOM)
        logger.info("DONE — %d actualités", result.get("actualites", 0))
    else:
        result = map_pays(ai, PAYS_CODE, PAYS_NOM, PAYS_REGION)
        logger.info("Mapping terminé — %d acteurs", result.get("acteurs", 0))
        # Actualités dans la foulée
        time.sleep(GROK_DELAY)
        news = map_news(ai, PAYS_CODE, PAYS_NOM)
        logger.info("Actualités terminées — %d news", news.get("actualites", 0))

    logger.info("DONE ✓")


if __name__ == "__main__":
    main()
