#!/usr/bin/env python3
"""
Opportunity Enricher Tier 2 — Scrape + Groq Cloud structuring.

Strategy:
  1. Fetch the URL + 1 subpage (eligibility/apply page)
  2. Send the cleaned text to Groq Llama 70B with strict JSON prompt
  3. Push structured result to FC API

Much more reliable than:
  - Pure scrape (no understanding)
  - Pure LLM autonomous (no real data, hallucination risk)
  - Gemini autonomous (quota issues)

Groq Cloud is fast (Llama 70B ~3s/call) and has generous free limits
(30 req/min, 6000 req/day).
"""
import json, logging, os, re, sys, time
from urllib.parse import urljoin, urlparse, urlencode
import requests
from bs4 import BeautifulSoup

try:
    import trafilatura
    HAS_TRAFILATURA = True
except ImportError:
    HAS_TRAFILATURA = False

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("groq_enricher")

FC_API_URL    = os.environ.get("FC_API_URL", "https://financeculture.fr").rstrip("/")
FC_API_KEY    = os.environ.get("FC_API_KEY", "")
GROQ_API_KEY  = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL    = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")

BATCH_SIZE    = int(os.environ.get("BATCH_SIZE", "15"))
STATUS_FILTER = os.environ.get("STATUS_FILTER", "failed").strip()
FORCE_ALL     = os.environ.get("FORCE_ALL", "0") == "1"
SINGLE_ID     = os.environ.get("OPP_ID", "").strip()
AUTO_THRESHOLD = 70

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 FCBot/1.0"
HEADERS = {"User-Agent": UA, "Accept-Language": "fr,en;q=0.7"}


# ── HTTP fetching ────────────────────────────────────────────────────────────

def normalize_url(url):
    if not url: return ""
    url = url.strip()
    if not re.match(r'^https?://', url):
        url = "https://" + url.lstrip("/")
    return url


def fetch_page(url, timeout=15):
    """Return (status, html_bytes, final_url) — handle SSL fallback."""
    for verify in (True, False):
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout,
                             allow_redirects=True, verify=verify)
            return r.status_code, r.content, r.url
        except Exception:
            continue
    return 0, b"", url


def extract_text(html_bytes):
    if HAS_TRAFILATURA:
        try:
            txt = trafilatura.extract(html_bytes, include_comments=False,
                                       include_tables=True, deduplicate=True)
            if txt and len(txt) > 200:
                return txt
        except Exception:
            pass
    try:
        soup = BeautifulSoup(html_bytes, "html.parser")
        for t in soup(["script", "style", "nav", "footer", "header", "aside"]):
            t.decompose()
        return soup.get_text(separator="\n", strip=True)
    except Exception:
        return ""


def follow_subpages(html_bytes, base_url, max_pages=1):
    KEYWORDS = ["eligibil", "apply", "candidat", "guideline", "conditions",
                "document", "criteria", "criter", "how"]
    try:
        soup = BeautifulSoup(html_bytes, "html.parser")
        base_domain = urlparse(base_url).netloc
        found = []
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            full = urljoin(base_url, href)
            if urlparse(full).netloc != base_domain:
                continue
            full_lower = full.lower()
            label_lower = (a.get_text() or "").strip().lower()
            if any(kw in full_lower or kw in label_lower for kw in KEYWORDS):
                if full not in found and full != base_url:
                    found.append(full)
            if len(found) >= max_pages:
                break
        return found[:max_pages]
    except Exception:
        return []


# ── Groq Cloud client ───────────────────────────────────────────────────────

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

EXTRACTION_PROMPT = """Tu es un expert qui structure des opportunités de financement culturel africain.

OPPORTUNITÉ :
- Titre        : {titre}
- Organisme    : {organisme}
- Type         : {type_opp}
- URL          : {url}

TEXTE EXTRAIT DU SITE WEB :
=== DÉBUT ===
{page_text}
=== FIN ===

À partir UNIQUEMENT du texte ci-dessus, extrais les informations suivantes en JSON.
Si une info n'est pas dans le texte, mets null. N'INVENTE RIEN.

Réponds avec UNIQUEMENT un objet JSON valide, sans préambule :
{{
  "description_courte":       "Résumé en 2 phrases (max 400 chars)",
  "description_longue":       "Description détaillée 2-4 paragraphes",
  "url_candidature_directe":  "URL directe formulaire ou null",
  "email_contact":            "email officiel ou null",
  "telephone_contact":        "téléphone ou null",
  "montant_raw":              "Montant tel qu'écrit ou null",
  "montant_min":              numéro_ou_null,
  "montant_max":              numéro_ou_null,
  "deadline":                 "YYYY-MM-DD ou null",
  "pays_eligibles":           ["pays/régions éligibles"],
  "stade_requis":             "idee|creation|production|diffusion|tous|null",
  "difficulte":               "faible|moyenne|elevee|tres_elevee",
  "avec_accompagnement":      true_ou_false,
  "prerequis":                "Liste des conditions, une par ligne",
  "documents_requis": [
    {{ "nom": "nom du doc", "description": "détails", "obligatoire": true, "format": "PDF|DOC|null" }}
  ],
  "processus_candidature": [
    {{ "etape": 1, "titre": "titre étape", "description": "détails", "duree_estimee": "1 semaine ou null" }}
  ],
  "criteres_evaluation": [
    {{ "critere": "nom critère", "ponderation": "30%", "description": "détails" }}
  ],
  "beneficiaires_passes": [],
  "confidence_score": 0_à_100
}}

CONFIDENCE_SCORE : commence à 100, retire 10 par champ majeur absent du texte.
Mieux vaut admettre l'absence de docs/processus que d'inventer."""


def groq_extract(prompt, max_retries=3):
    """Call Groq Cloud, return text response."""
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": GROQ_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
        "max_tokens": 4000,
        "response_format": {"type": "json_object"},
    }
    for attempt in range(max_retries):
        try:
            r = requests.post(GROQ_URL, headers=headers, json=body, timeout=60)
            if r.status_code == 429:
                wait = 15  # short wait, then give up
                logger.warning("Groq 429 — wait %ds (attempt %d/2)", wait, attempt+1)
                time.sleep(wait)
                continue
            if r.status_code >= 500:
                wait = 10 * (attempt + 1)
                logger.warning("Groq %d — wait %ds", r.status_code, wait)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except Exception as e:
            logger.warning("Groq error attempt %d: %s", attempt + 1, e)
            if attempt < max_retries - 1:
                time.sleep(5)
    return ""


def parse_json(text):
    text = re.sub(r"```(?:json)?\s*|\s*```", "", text).strip()
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError as e:
            logger.warning("JSON parse error: %s", e)
    return {}


# ── FC API ──────────────────────────────────────────────────────────────────

def fetch_opportunities():
    if SINGLE_ID:
        r = requests.get(f"{FC_API_URL}/api/opportunites/sync",
                         headers={"Authorization": f"Bearer {FC_API_KEY}"}, timeout=20)
        if not r.ok: return []
        all_opps = r.json().get("data", [])
        m = next((o for o in all_opps if str(o.get("id")) == SINGLE_ID), None)
        return [m] if m else []

    params = {"limit": BATCH_SIZE}
    if STATUS_FILTER: params["status"] = STATUS_FILTER
    if FORCE_ALL: params["force"] = "1"
    try:
        r = requests.get(f"{FC_API_URL}/api/opportunites/actives",
                         headers={"Authorization": f"Bearer {FC_API_KEY}"},
                         params=params, timeout=30)
        if r.ok: return r.json().get("data", [])
    except Exception as e:
        logger.error("Fetch failed: %s", e)
    return []


def push_enrichment(opp_id, payload, score):
    body = {**payload, "enrichi_score": score,
            "apply_to_fiche": score >= AUTO_THRESHOLD}
    headers = {
        "Authorization": f"Bearer {FC_API_KEY}",
        "Content-Type":  "application/json",
        "Accept":        "application/json",
        "User-Agent":    "FCGroqEnricher/1.0",
    }
    for attempt in range(3):
        try:
            r = requests.post(f"{FC_API_URL}/api/opportunites/{opp_id}/enrich",
                              headers=headers, json=body, timeout=30)
            if r.status_code in (503, 429, 502):
                wait = 30 + 30 * attempt   # 30 / 60 / 90
                logger.warning("Firewall %d for #%d — wait %ds (attempt %d)", r.status_code, opp_id, wait, attempt+1)
                time.sleep(wait)
                continue
            if not r.ok:
                logger.warning("Push %d: %d %s", opp_id, r.status_code, r.text[:150])
            return r.ok
        except Exception as e:
            logger.warning("Push error %d: %s", opp_id, e)
            if attempt < 2: time.sleep(5)
    return False


# ── Main pipeline ───────────────────────────────────────────────────────────

def enrich_one(opp):
    opp_id = opp.get("id")
    url = normalize_url(opp.get("url") or opp.get("source_url") or "")
    titre = opp.get("titre", "")
    organisme = opp.get("organisme", "")

    logger.info("▶ #%s %s — %s", opp_id, titre[:55], url[:60] if url else "(no URL)")

    if not url:
        push_enrichment(opp_id, {"enrichi_status": "failed",
                                  "enrichi_meta": {"reason": "no_url", "provider": "groq"}}, 0)
        return {"id": opp_id, "ok": False, "score": 0}

    # Step 1: Fetch main + 1 subpage
    status, html, final_url = fetch_page(url)
    if status == 0 or status >= 400 or not html:
        push_enrichment(opp_id, {"enrichi_status": "failed",
                                  "enrichi_meta": {"reason": f"fetch_{status}", "provider": "groq"}}, 0)
        return {"id": opp_id, "ok": False, "score": 0}

    text = extract_text(html)
    sub_urls = follow_subpages(html, final_url, max_pages=1)
    for sub in sub_urls:
        sc, sh, _ = fetch_page(sub, timeout=10)
        if sc == 200 and sh:
            stxt = extract_text(sh)
            if stxt and len(stxt) > 200:
                text = text + "\n\n--- PAGE: " + sub + " ---\n" + stxt
        time.sleep(0.3)

    # Limit text to ~10000 chars (≈ 3000 tokens, well under Groq context)
    if len(text) > 10000:
        text = text[:10000] + "\n[...truncated]"

    if len(text) < 200:
        push_enrichment(opp_id, {"enrichi_status": "failed",
                                  "enrichi_meta": {"reason": "page_empty", "provider": "groq"}}, 0)
        return {"id": opp_id, "ok": False, "score": 0}

    # Step 2: Send to Groq Llama for structuring
    prompt = EXTRACTION_PROMPT.format(
        titre=titre, organisme=organisme or "—",
        type_opp=opp.get("type") or "—",
        url=final_url,
        page_text=text,
    )

    response = groq_extract(prompt)
    if not response:
        push_enrichment(opp_id, {"enrichi_status": "failed",
                                  "enrichi_meta": {"reason": "groq_empty", "provider": "groq"}}, 0)
        return {"id": opp_id, "ok": False, "score": 0}

    data = parse_json(response)
    if not data:
        push_enrichment(opp_id, {"enrichi_status": "failed",
                                  "enrichi_meta": {"reason": "json_parse", "provider": "groq"}}, 0)
        return {"id": opp_id, "ok": False, "score": 0}

    score = int(data.get("confidence_score", 0) or 0)

    payload = {k: v for k, v in data.items()
               if k not in ("confidence_score", "sources_verifiees")}
    payload["source_url"] = final_url
    payload["enrichi_meta"] = {
        "provider":    "groq_llama70b",
        "domain":      urlparse(final_url).netloc,
        "subpages":    len(sub_urls),
        "scraped_at":  time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    if payload.get("deadline"):
        try:
            from datetime import datetime
            datetime.strptime(payload["deadline"], "%Y-%m-%d")
        except (ValueError, TypeError):
            payload["deadline"] = None
    for k in ("montant_min", "montant_max"):
        if payload.get(k) is not None:
            try: payload[k] = float(payload[k])
            except (ValueError, TypeError): payload[k] = None

    # Trim payload to avoid o2switch firewall 503 on large POSTs
    if isinstance(payload.get("description_longue"), str):
        payload["description_longue"] = payload["description_longue"][:3000]
    if isinstance(payload.get("description_courte"), str):
        payload["description_courte"] = payload["description_courte"][:500]
    # Convert prerequis to string if LLM returned an array
    if isinstance(payload.get("prerequis"), list):
        payload["prerequis"] = "\n".join(
            str(item) for item in payload["prerequis"] if item
        )
    if isinstance(payload.get("prerequis"), str):
        payload["prerequis"] = payload["prerequis"][:1500]
    for key in ("documents_requis", "processus_candidature", "criteres_evaluation"):
        if isinstance(payload.get(key), list):
            payload[key] = payload[key][:6]
            for item in payload[key]:
                if isinstance(item, dict):
                    for k, v in list(item.items()):
                        if isinstance(v, str) and len(v) > 300:
                            item[k] = v[:300]
    success = push_enrichment(opp_id, payload, score)
    auto = score >= AUTO_THRESHOLD
    logger.info("  → score %d/100 · %s · %s",
                score,
                "✓ auto-applied" if auto else "needs review",
                "saved" if success else "save FAIL")
    return {"id": opp_id, "ok": success, "score": score, "auto_applied": auto}


def main():
    if not (FC_API_URL and FC_API_KEY and GROQ_API_KEY):
        logger.error("Missing required env vars")
        sys.exit(1)

    logger.info("═══════════════════════════════════════════════")
    logger.info("FC Tier 2 Enricher — Groq Llama 70B (scrape+LLM)")
    logger.info("Mode: %s | Batch: %d | Status: %s",
                f"single={SINGLE_ID}" if SINGLE_ID else "batch",
                BATCH_SIZE, STATUS_FILTER or "—")
    logger.info("═══════════════════════════════════════════════")

    opps = fetch_opportunities()
    logger.info("Fetched %d opportunit(y/ies)", len(opps))
    if not opps:
        logger.info("Nothing to do.")
        return

    results = []
    for opp in opps:
        try:
            results.append(enrich_one(opp))
        except Exception as e:
            logger.error("Error #%s: %s", opp.get("id"), e)
            results.append({"id": opp.get("id"), "ok": False, "score": 0})
        time.sleep(8.0)  # respect o2switch firewall on POST

    total = len(results)
    ok = sum(1 for r in results if r.get("ok"))
    auto = sum(1 for r in results if r.get("auto_applied"))
    avg = sum(r["score"] for r in results) / max(total, 1)
    logger.info("═══════════════════════════════════════════════")
    logger.info("Summary: %d processed | %d saved | %d auto-applied | avg %.0f",
                total, ok, auto, avg)


if __name__ == "__main__":
    main()
