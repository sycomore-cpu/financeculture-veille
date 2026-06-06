#!/usr/bin/env python3
"""
FC Ecosystem Mapper — Cartographie des écosystèmes ICC pour les 54 pays africains
===================================================================================
IA: Groq (Llama-3.3-70b, prioritaire) → xAI Grok (si XAI_API_KEY) → Gemini (backup)

Stratégie multi-sources (GIZ Ecosystem Mapping 2022 + Colombia Guide 2007) :
  8 passes sectorielles ICC + 1 pass cross + actualités
"""
import json, logging, os, re, sys, time
from typing import Optional
import requests

# ── IA providers ───────────────────────────────────────────────────────────────
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
GROQ_API_KEY       = os.environ.get("GROQ_API_KEY", "")
CEREBRAS_API_KEY   = os.environ.get("CEREBRAS_API_KEY", "")
XAI_API_KEY        = os.environ.get("XAI_API_KEY", "")
GEMINI_API_KEY     = os.environ.get("GEMINI_API_KEY", "")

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

OPENROUTER_DELAY = 3.0  # OpenRouter free tier ~50 req/min
GROQ_DELAY   = 2.0    # Groq is fast
CEREBRAS_DELAY = 2.0  # Cerebras free tier ~30 req/min, very fast
XAI_DELAY    = 4.0
GEMINI_DELAY = 7.0
API_DELAY    = 2.0
MAX_RETRIES  = 3

HEADERS_API = {
    "Authorization": f"Bearer {FC_API_KEY}",
    "Content-Type":  "application/json",
    "Accept":        "application/json",
    # UA "browser-like" — PowerBoost o2switch bloque les UA contenant "bot/mapper/scraper"
    "User-Agent":    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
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
    """
    Priority: Groq (groq.com / Llama-3.3) → xAI Grok → Gemini
    All exposed via the same OpenAI-compatible interface.
    """

    def __init__(self):
        self.providers = []   # list of (name, client_or_model, model_str, delay)
        self.dead = set()     # provider names that exhausted their quota during this run

        # 1. Cerebras (free tier 30 req/min, ultra fast, quota indépendant)
        if HAS_OPENAI and CEREBRAS_API_KEY:
            client = _OpenAI(api_key=CEREBRAS_API_KEY, base_url="https://api.cerebras.ai/v1")
            # Cerebras model id: "llama3.3-70b" (sans tiret avant 70b)
            self.providers.append(("Cerebras", client, "llama3.3-70b", CEREBRAS_DELAY))
            logger.info("IA provider: Cerebras (Llama-3.3-70b) — prioritaire")

        # 2. OpenRouter — modèles free en rotation
        if HAS_OPENAI and OPENROUTER_API_KEY:
            client = _OpenAI(
                api_key=OPENROUTER_API_KEY,
                base_url="https://openrouter.ai/api/v1",
                default_headers={
                    "HTTP-Referer": "https://financeculture.fr",
                    "X-Title": "FinanceCulture Ecosystem Mapper",
                },
            )
            # Modèles validés disponibles en :free (les 2 retirés renvoyaient 404)
            for model_name in [
                "meta-llama/llama-3.3-70b-instruct:free",
                "meta-llama/llama-3.2-3b-instruct:free",
            ]:
                short_name = f"OpenRouter[{model_name.split('/')[-1].split(':')[0]}]"
                self.providers.append((short_name, client, model_name, OPENROUTER_DELAY))
            logger.info("IA provider: OpenRouter (2 modèles free Llama)")

        # 3. Groq (groq.com — fast, generous free tier)
        if HAS_OPENAI and GROQ_API_KEY:
            client = _OpenAI(api_key=GROQ_API_KEY, base_url="https://api.groq.com/openai/v1")
            self.providers.append(("Groq", client, "llama-3.3-70b-versatile", GROQ_DELAY))
            logger.info("IA provider: Groq (Llama-3.3-70b)")

        # 2. xAI Grok (if key provided)
        if HAS_OPENAI and XAI_API_KEY:
            client = _OpenAI(api_key=XAI_API_KEY, base_url="https://api.x.ai/v1")
            self.providers.append(("xAI Grok", client, "grok-3-mini", XAI_DELAY))
            logger.info("IA provider: xAI Grok")

        # 3. Gemini (backup — may hit quota on free tier)
        if HAS_GEMINI and GEMINI_API_KEY:
            genai.configure(api_key=GEMINI_API_KEY)
            # Try gemini-1.5-flash first (different quota bucket from 2.0-flash)
            model = genai.GenerativeModel(
                "gemini-1.5-flash",
                generation_config={"temperature": 0.3, "response_mime_type": "application/json"}
            )
            self.providers.append(("Gemini", model, "gemini-1.5-flash", GEMINI_DELAY))
            logger.info("IA provider: Gemini (backup)")

        if not self.providers:
            raise RuntimeError(
                "Aucun fournisseur IA disponible.\n"
                "Requis: GROQ_API_KEY (recommandé) ou XAI_API_KEY ou GEMINI_API_KEY"
            )

    def generate(self, prompt: str) -> Optional[str]:
        """Try each provider in order until one succeeds.
        Once a provider's quota is exhausted within this run, it is marked dead
        and skipped for subsequent prompts (avoids burning 10+ min on backoffs)."""
        for name, client_or_model, model_str, delay in self.providers:
            if name in self.dead:
                continue
            text = self._try_provider(name, client_or_model, model_str, prompt, delay)
            if text:
                return text
            logger.warning("Provider %s failed, trying next...", name)
        logger.error("All AI providers failed for this prompt.")
        return None

    def _try_provider(self, name: str, client_or_model, model_str: str,
                      prompt: str, delay: float) -> Optional[str]:
        # OpenAI-compatible (Groq / xAI)
        if isinstance(client_or_model, _OpenAI if HAS_OPENAI else type(None)):
            # OpenRouter "free" Llama refuse response_format=json_object → fallback prompt-only
            supports_json_mode = not name.startswith("OpenRouter[llama")
            for attempt in range(MAX_RETRIES):
                try:
                    kwargs = dict(
                        model=model_str,
                        messages=[
                            {"role": "system", "content":
                             "Tu es un expert en ICC africaines. "
                             "Réponds UNIQUEMENT en JSON valide, sans markdown ni backticks."},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0.3,
                        max_tokens=4096,
                    )
                    if supports_json_mode:
                        kwargs["response_format"] = {"type": "json_object"}
                    response = client_or_model.chat.completions.create(**kwargs)
                    text = response.choices[0].message.content.strip()
                    # nettoyer un éventuel ```json wrap
                    if text.startswith("```"):
                        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
                    time.sleep(delay)
                    return text
                except Exception as e:
                    err = str(e)
                    # 404 = modèle inexistant (ex: deepseek free retiré) → mort définitif
                    if "404" in err or "No endpoints found" in err:
                        logger.error("%s model not available (404) — marking dead", name)
                        self.dead.add(name)
                        break
                    if "429" in err or "rate_limit" in err.lower():
                        # retry_after_seconds depuis le message si dispo
                        retry_after = None
                        import re as _re
                        m = _re.search(r"retry[_-]after[\"\\'\s:=]+(\d+)", err, _re.I)
                        if m:
                            retry_after = int(m.group(1))
                        if retry_after and retry_after < 20:
                            wait = retry_after + 1
                        else:
                            wait = min(5 * (attempt + 1), 15)
                        logger.warning("%s rate limit — attente %ds (tentative %d)", name, wait, attempt+1)
                        time.sleep(wait)
                        continue
                    logger.error("%s error: %s", name, err[:200])
                    break
            else:
                # Toutes les tentatives ont consommé un 429 → quota probablement épuisé pour la run
                logger.warning("%s rate-limited %d times — marking dead for this run", name, MAX_RETRIES)
                self.dead.add(name)

        # Gemini (google.generativeai)
        elif HAS_GEMINI and hasattr(client_or_model, 'generate_content'):
            # Quota Gemini free = journalier → inutile de re-tester dans la même run
            for attempt in range(2):  # 2 tentatives suffisent
                try:
                    resp = client_or_model.generate_content(prompt)
                    time.sleep(delay)
                    return resp.text
                except Exception as e:
                    err = str(e)
                    if "429" in err or "quota" in err.lower() or "rate" in err.lower():
                        if attempt == 0:
                            # Une seule courte attente pour distinguer rate-limit temporaire vs quota épuisé
                            logger.warning("Gemini rate/quota — attente 15s (tentative 1)")
                            time.sleep(15)
                            continue
                        logger.warning("Gemini quota épuisé — marking dead for this run")
                        self.dead.add(name)
                        break
                    logger.error("Gemini error: %s", err[:200])
                    break

        return None


# ── FC API ─────────────────────────────────────────────────────────────────────
def api_post(path: str, data: dict, retries: int = 5) -> Optional[dict]:
    url = f"{FC_API_URL}/api/{path}"
    for attempt in range(retries):
        try:
            r = requests.post(url, headers=HEADERS_API, json=data, timeout=30)
            if r.status_code in (503, 502, 429):
                # PowerBoost firewall — backoff long (le blocage IP dure ~30-90s)
                wait = min(20 + 30 * attempt, 120)
                logger.warning("FC API firewall %d (tentative %d/%d) — wait %ds",
                               r.status_code, attempt + 1, retries, wait)
                time.sleep(wait)
                continue
            if r.ok:
                return r.json()
            logger.error("FC API %s: %d %s", path, r.status_code, r.text[:200])
            return None
        except Exception as e:
            logger.warning("FC API error: %s", e)
            if attempt < retries - 1:
                time.sleep(5)
    logger.error("FC API %s — abandon après %d tentatives", path, retries)
    return None

def api_patch(path: str, data: dict) -> Optional[dict]:
    url = f"{FC_API_URL}/api/{path}"
    try:
        r = requests.patch(url, headers=HEADERS_API, json=data, timeout=30)
        if r.ok:
            return r.json()
    except Exception as e:
        logger.warning("FC API PATCH error: %s", e)
    return None


# ── Prompts ────────────────────────────────────────────────────────────────────
MAPPING_PROMPT = """Tu es un expert senior en Industries Culturelles et Créatives (ICC) africaines.

PAYS : {pays_nom} ({pays_code}) | RÉGION : {region}
SECTEUR : {secteur_code} — {secteur_desc}

MISSION : Cartographie les organisations et acteurs ICC de ce secteur dans ce pays.

CADRE (GIZ 2022 + Colombia Guide 2007) :
- Cercle 1 praticiens : artistes, labels, studios, compagnies de production
- Cercle 2 intermédiaires : centres culturels, festivals, incubateurs, écoles, ONG
- Cercle 3 environnement : fonds culturels, réseaux, instituts, ministère de la culture

Pour chaque acteur :
- "nom" (string) : nom complet officiel
- "type" (string) : festival | centre_culturel | incubateur | ong | fondation | agence_ingenierie | ecole_formation | label_musical | media_culturel | association | reseau | fonds | entreprise_creative | autre
- "secteurs" (array) : codes parmi MU AV SV AD MT LE GP AC
- "ville" (string|null)
- "site_web" (string|null) : URL officielle si connue
- "email" (string|null)
- "telephone" (string|null)
- "linkedin_url" (string|null)
- "facebook_url" (string|null)
- "responsables" (array) : [{{"nom":"...","titre":"...","email":null,"linkedin":null}}]
- "nb_employes_min" (int|null)
- "nb_employes_max" (int|null)
- "annee_fondation" (int|null)
- "description_fr" (string) : 100-300 mots factuels
- "modele_financement" (string) : public | prive | mixte | international | endogene | inconnu
- "sources_financement" (array) : ["AFD","UE/ACP","USAID", etc.]
- "reseaux" (array) : ["Arterial Network","AWA", etc.]
- "source_url" (string|null) : URL source de l'info
- "source_type" (string) : "groq"

Vise 8-20 acteurs réels et vérifiables.

Réponds UNIQUEMENT en JSON :
{{"acteurs": [...], "meta": {{"secteur": "{secteur_code}", "nb_acteurs": 0, "note_qualite": "haute|moyenne|faible", "commentaire": "..."}}}}"""

NEWS_PROMPT = """Tu es un veilleur spécialisé ICC africaines pour FinanceCulture.
PAYS : {pays_nom} ({pays_code}) | DATE : {date}

MISSION : Trouve les actualités culturelles importantes des 3 derniers mois.

Cherche : festivals, financements, prix, fermetures, politiques culturelles, partenariats, lancements.

Pour chaque actualité :
- "titre" (string) : titre factuel
- "resume" (string) : 50-150 mots
- "source_url" (string|null) : URL article/communiqué
- "source_nom" (string|null) : nom du média
- "date_publication" (string) : YYYY-MM-DD
- "categorie" (string) : evenement | financement | prix | partenariat | nomination | politique | lancement | fermeture | autre
- "acteur_nom" (string|null) : organisation concernée
- "tags" (array) : mots-clés
- "importance" (int) : 1-5

Vise 5-15 actualités récentes et vérifiables.

Réponds UNIQUEMENT en JSON :
{{"actualites": [...], "meta": {{"pays": "{pays_code}", "nb_trouvees": 0}}}}"""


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
                    a.setdefault("source_type", "groq")
                all_acteurs.extend(acteurs)
                logger.info("    %d acteurs (qualité: %s)", len(acteurs),
                            data.get("meta", {}).get("note_qualite", "?"))
            except json.JSONDecodeError as e:
                logger.error("JSON parse error secteur %s: %s | text: %s", secteur_code, e, text[:100])
                errors.append({"secteur": secteur_code, "error": f"json: {e}"})
        else:
            errors.append({"secteur": secteur_code, "error": "all providers failed"})

    # 1 pass cross-secteurs
    logger.info("  → Pass cross-secteurs")
    cross_prompt = MAPPING_PROMPT.format(
        pays_nom=pays_nom, pays_code=pays_code, region=region,
        secteur_code="CROSS",
        secteur_desc="Structures transversales ICC : incubateurs, fonds culturels panafricains, réseaux professionnels, ministère de la culture, universités de formation artistique, instituts étrangers (Institut Français, Goethe Institut, Alliance Française, British Council, USAID, AFD)",
    )
    text = ai.generate(cross_prompt)
    if text:
        try:
            data = json.loads(text)
            acteurs = data.get("acteurs", [])
            for a in acteurs:
                a.setdefault("source_type", "groq")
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

    # Push to FC API par chunks de 5 acteurs (firewall o2switch bloque payloads volumineux)
    CHUNK_SIZE = 5
    total_created = 0
    total_updated = 0
    chunks = [unique[i:i+CHUNK_SIZE] for i in range(0, len(unique), CHUNK_SIZE)]
    logger.info("Import en %d chunks de %d acteurs max", len(chunks), CHUNK_SIZE)

    for chunk_idx, chunk in enumerate(chunks, 1):
        result = api_post("ecosysteme/acteurs/import", {
            "pays_code": pays_code, "run_id": run_id, "acteurs": chunk,
        })
        if result:
            c = result.get("created", 0)
            u = result.get("updated", 0)
            total_created += c
            total_updated += u
            logger.info("  Chunk %d/%d: +%d créés, %d MAJ", chunk_idx, len(chunks), c, u)
        else:
            logger.warning("  Chunk %d/%d FAILED (firewall ou validation)", chunk_idx, len(chunks))
            errors.append({"step": f"import_chunk_{chunk_idx}", "error": "API failed"})
        time.sleep(API_DELAY)  # 2s entre chunks pour ne pas trigger le firewall

    logger.info("Import total: +%d créés, %d MAJ (sur %d acteurs envoyés)", total_created, total_updated, len(unique))
    result = {"created": total_created, "updated": total_updated}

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
        logger.error("PAYS_CODE manquant (variable d'environnement)"); sys.exit(1)

    logger.info("══════════════════════════════════════════════════════")
    logger.info("FC Ecosystem Mapper")
    logger.info("Pays   : %s (%s) | Mode: %s", PAYS_NOM, PAYS_CODE, MODE)
    logger.info("Groq   : %s", "✓ (prioritaire)" if GROQ_API_KEY else "✗")
    logger.info("xAI    : %s", "✓" if XAI_API_KEY else "✗")
    logger.info("Gemini : %s", "✓ (backup)" if GEMINI_API_KEY else "✗")
    logger.info("══════════════════════════════════════════════════════")

    ai = AIClient()

    if MODE == "news":
        result = map_news(ai, PAYS_CODE, PAYS_NOM)
        logger.info("DONE — %d actualités", result.get("actualites", 0))
    else:
        result = map_pays(ai, PAYS_CODE, PAYS_NOM, PAYS_REGION)
        logger.info("Mapping terminé — %d acteurs (%d erreurs)",
                    result.get("acteurs", 0), result.get("errors", 0))
        # Actualités dans la foulée
        time.sleep(GROQ_DELAY)
        news = map_news(ai, PAYS_CODE, PAYS_NOM)
        logger.info("Actualités — %d news", news.get("actualites", 0))

    logger.info("DONE ✓")


if __name__ == "__main__":
    main()
