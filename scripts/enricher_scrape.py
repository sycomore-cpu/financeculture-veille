#!/usr/bin/env python3
"""
Opportunity Enricher (Scrape Tier) — NO AI, pure HTTP + BeautifulSoup + regex.

Strategy:
  1. Fetch the opportunity's URL
  2. Extract description, emails, phones, dates, PDF/form links
  3. Identify document/process sections via heuristics
  4. Score confidence by how much was successfully extracted
  5. Push to FC API (auto-applies if score ≥ 70)

Much more reliable than AI for basic fields. AI tier (Grok/Gemini) is reserved
for opportunities where deeper structured extraction is needed.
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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("scrape")

FC_API_URL = os.environ.get("FC_API_URL", "https://financeculture.fr").rstrip("/")
FC_API_KEY = os.environ.get("FC_API_KEY", "")

BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "30"))
FORCE_ALL  = os.environ.get("FORCE_ALL", "0") == "1"
SINGLE_ID  = os.environ.get("OPP_ID", "").strip()
AUTO_MODE  = os.environ.get("AUTO_MODE", "0") == "1"
AUTO_THRESHOLD = 70  # lower than AI because scrape doesn't get docs/process

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 FCBot/1.0"
HEADERS = {"User-Agent": UA, "Accept-Language": "fr,en;q=0.7"}


# ── Regex patterns ──────────────────────────────────────────────────────────

EMAIL_RX = re.compile(
    r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})"
)
PHONE_RX = re.compile(
    r"\+?\d[\d\s().-]{8,18}\d"
)
DATE_RX_PATTERNS = [
    # ISO YYYY-MM-DD
    (re.compile(r"(20\d{2})-(\d{1,2})-(\d{1,2})"), "%Y-%m-%d"),
    # DD/MM/YYYY
    (re.compile(r"(\d{1,2})/(\d{1,2})/(20\d{2})"), "%d/%m/%Y"),
    # DD-MM-YYYY
    (re.compile(r"(\d{1,2})-(\d{1,2})-(20\d{2})"), "%d-%m-%Y"),
]

# Section header keywords (lowercase, accents removed)
SECTION_KEYWORDS = {
    "documents": ["document", "piece", "pieces a fournir", "pieces requises",
                  "documents requis", "dossier de candidature",
                  "required documents", "supporting documents",
                  "what you need", "application materials"],
    "eligibility": ["eligibilite", "conditions d eligibilite", "criteres d eligibilite",
                    "qui peut postuler", "qui peut candidater", "for who",
                    "eligibility", "eligibility criteria", "who can apply"],
    "process": ["processus", "comment candidater", "etapes", "comment postuler",
                "procedure", "marche a suivre", "how to apply",
                "application process", "process", "steps"],
    "deadline": ["date limite", "deadline", "echeance", "delai"],
    "contact": ["contact", "nous contacter", "renseignements", "informations"],
}


def _normalize(s: str) -> str:
    """Lowercase + remove accents for matching."""
    import unicodedata
    s = s.lower()
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


# ── Fetcher ─────────────────────────────────────────────────────────────────



# ── URL recovery via DuckDuckGo (no API key needed) ─────────────────────────

DDG_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 FCBot/1.0",
    "Accept": "text/html",
}

# Sites to deprioritize in search results (aggregators, news)
NOISE_DOMAINS = {
    "wikipedia.org", "facebook.com", "twitter.com", "x.com", "linkedin.com",
    "instagram.com", "youtube.com", "vimeo.com", "medium.com",
    "fundsforngos.org",  # aggregator
    "afri-carrieres.com",
    "crocinfos.net",
    "africaeuropeinnovation.net",
    "cfo-ea.com",
}


def normalize_url(url: str) -> str:
    """Add https:// if scheme is missing."""
    if not url: return ""
    url = url.strip()
    if not url: return ""
    if not re.match(r'^https?://', url):
        url = "https://" + url.lstrip("/")
    return url


def is_useful_domain(url: str) -> bool:
    """Check if URL is on a useful (non-noise) domain."""
    domain = urlparse(url).netloc.lower().replace("www.", "")
    return not any(noise in domain for noise in NOISE_DOMAINS)


def ddg_search(query: str, max_results: int = 5) -> list:
    """Use DuckDuckGo HTML interface to find URLs (no key needed)."""
    try:
        params = {"q": query, "kl": "wt-wt"}
        url = "https://html.duckduckgo.com/html/?" + urlencode(params)
        r = requests.post(url, headers=DDG_HEADERS, timeout=15)
        if not r.ok:
            return []
        soup = BeautifulSoup(r.content, "html.parser")
        results = []
        for a in soup.find_all("a", class_="result__a"):
            href = a.get("href", "")
            if href and "uddg=" in href:
                # DDG wraps result URLs
                import urllib.parse as up
                qs = up.parse_qs(up.urlparse(href).query)
                href = qs.get("uddg", [None])[0]
            if href and href.startswith("http") and is_useful_domain(href):
                results.append(href)
            if len(results) >= max_results:
                break
        return results
    except Exception as e:
        logger.debug("DDG search failed: %s", e)
        return []


def find_official_url(titre: str, organisme: str) -> str:
    """Try to find the official application page via DDG."""
    queries = []
    if organisme:
        queries.append(f'"{organisme}" {titre} apply candidature')
        queries.append(f'{organisme} {titre} eligibility')
    queries.append(f'{titre} application official site')

    for q in queries:
        results = ddg_search(q, max_results=3)
        if results:
            return results[0]
        time.sleep(0.5)
    return ""


def follow_subpages(html_bytes: bytes, base_url: str, max_pages: int = 3) -> list:
    """Find subpages within the same domain matching keywords (about, eligibility, apply...)."""
    KEYWORDS = ["eligibil", "apply", "candidat", "about", "guideline", "conditions",
                "comment", "process", "document", "criteria", "criter"]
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


def fetch_page(url: str, timeout: int = 10) -> tuple:
    """Return (status_code, html_bytes, final_url)."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True, verify=True)
        return r.status_code, r.content, r.url
    except requests.exceptions.SSLError:
        try:
            r = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True, verify=False)
            return r.status_code, r.content, r.url
        except Exception as e:
            logger.debug("Fetch SSL+plain fail %s: %s", url, e)
    except Exception as e:
        logger.debug("Fetch %s: %s", url, e)
    return 0, b"", url


# ── Extractors ──────────────────────────────────────────────────────────────

def extract_text(html_bytes: bytes) -> str:
    """Clean text from HTML using trafilatura if available, else BS4."""
    if HAS_TRAFILATURA:
        try:
            txt = trafilatura.extract(html_bytes, include_comments=False,
                                       include_tables=True, deduplicate=True)
            if txt and len(txt) > 200:
                return txt
        except Exception:
            pass
    # Fallback BS4
    try:
        soup = BeautifulSoup(html_bytes, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        return soup.get_text(separator="\n", strip=True)
    except Exception:
        return ""


def extract_meta_description(html_bytes: bytes) -> str:
    """Try og:description / meta description."""
    try:
        soup = BeautifulSoup(html_bytes, "html.parser")
        for sel in [
            {"property": "og:description"},
            {"name": "description"},
            {"name": "twitter:description"},
        ]:
            tag = soup.find("meta", attrs=sel)
            if tag and tag.get("content"):
                return tag["content"].strip()
    except Exception:
        pass
    return ""


def extract_emails(text: str, base_domain: str = None) -> list:
    """Extract emails, prefer ones matching the base domain."""
    candidates = set(EMAIL_RX.findall(text))
    # Filter obvious noise
    candidates = {e for e in candidates if not e.endswith((".png", ".jpg", ".gif", ".webp"))}
    candidates = {e for e in candidates if "example.com" not in e and "yourdomain" not in e}
    # Prefer same-domain
    if base_domain:
        same = [e for e in candidates if base_domain in e]
        if same: return same[:3]
    return list(candidates)[:3]


def extract_phones(text: str) -> list:
    """Extract phone numbers (international or local)."""
    matches = PHONE_RX.findall(text)
    # Filter: keep ones with 10+ digits
    matches = [m.strip() for m in matches if sum(c.isdigit() for c in m) >= 10]
    return matches[:2]


def extract_deadlines(text: str) -> list:
    """Find dates that look like deadlines."""
    found = []
    for pat, fmt in DATE_RX_PATTERNS:
        for m in pat.finditer(text):
            try:
                from datetime import datetime
                if fmt == "%Y-%m-%d":
                    d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                else:
                    d = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                from datetime import datetime as dt
                # Only future dates
                if d > dt.now():
                    found.append(d.strftime("%Y-%m-%d"))
            except (ValueError, TypeError):
                pass
    return sorted(set(found))[:3]


def extract_links(html_bytes: bytes, base_url: str) -> dict:
    """Extract PDF, form, and apply links."""
    out = {"pdfs": [], "forms": [], "apply": []}
    try:
        soup = BeautifulSoup(html_bytes, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not href or href.startswith("#"): continue
            full = urljoin(base_url, href)
            label = (a.get_text() or "").strip().lower()

            if href.lower().endswith(".pdf") or "pdf" in label:
                out["pdfs"].append(full)
            if href.lower().endswith((".doc", ".docx")):
                out["pdfs"].append(full)
            if "form" in href.lower() or "candidat" in href.lower() or \
               "appliqu" in href.lower() or "postul" in href.lower():
                out["forms"].append(full)
            if "candidat" in label or "postul" in label or \
               "apply now" in label or "apply" == label or "register" in label:
                out["apply"].append(full)
    except Exception:
        pass
    out = {k: list(dict.fromkeys(v))[:5] for k, v in out.items()}
    return out


def extract_section(text: str, keywords: list) -> str:
    """Find a section in plain text after a header matching any keyword."""
    norm_text = _normalize(text)
    norm_kws = [_normalize(k) for k in keywords]

    best_pos = -1
    best_kw = ""
    for kw in norm_kws:
        idx = norm_text.find(kw)
        if idx > 0 and (best_pos < 0 or idx < best_pos):
            best_pos = idx
            best_kw = kw

    if best_pos < 0:
        return ""

    # Get original case text after this position
    snippet = text[best_pos:best_pos + 2000]
    # Cut at next heading-like line (>30 chars uppercase) or end
    lines = snippet.split("\n")
    out_lines = []
    seen_first = False
    for line in lines:
        line_strip = line.strip()
        if not line_strip and seen_first:
            if len(out_lines) > 5: break
            continue
        if seen_first and line_strip.isupper() and len(line_strip) > 20:
            break
        out_lines.append(line)
        if line_strip: seen_first = True
        if len(out_lines) > 30: break
    return "\n".join(out_lines).strip()[:1500]


def parse_documents_list(section_text: str) -> list:
    """Try to parse a list of document names from a section."""
    if not section_text: return []
    docs = []
    # Look for bullet/numbered lines
    for line in section_text.split("\n"):
        line = line.strip()
        if not line: continue
        # Bullet patterns
        if re.match(r"^(?:[-*•]|\d+[.)]\s)", line):
            doc_name = re.sub(r"^(?:[-*•]\s*|\d+[.)]\s*)", "", line).strip()
            if 3 < len(doc_name) < 200:
                docs.append({
                    "nom": doc_name[:150],
                    "description": None,
                    "obligatoire": True,
                    "format": "PDF" if "pdf" in doc_name.lower() else None,
                })
        if len(docs) >= 10: break
    return docs


# ── Confidence scoring ──────────────────────────────────────────────────────

def score_confidence(payload: dict) -> int:
    """Score 0-100 based on what was successfully extracted."""
    points = 0
    # Each field worth points
    if payload.get("description_longue") and len(payload["description_longue"]) > 300:
        points += 25
    elif payload.get("description_longue"):
        points += 15

    if payload.get("email_contact"):                 points += 15
    if payload.get("telephone_contact"):             points += 5
    if payload.get("url_candidature_directe"):       points += 10
    if payload.get("deadline"):                      points += 10
    if payload.get("documents_requis"):
        points += min(15, len(payload["documents_requis"]) * 3)
    if payload.get("processus_candidature"):         points += 5
    if payload.get("source_url"):                    points += 10
    if payload.get("description_courte"):            points += 5

    return min(100, points)


# ── FC API client ───────────────────────────────────────────────────────────

def fetch_opportunities():
    if SINGLE_ID:
        r = requests.get(f"{FC_API_URL}/api/opportunites/sync",
                         headers={"Authorization": f"Bearer {FC_API_KEY}"}, timeout=20)
        if not r.ok: return []
        all_opps = r.json().get("data", [])
        m = next((o for o in all_opps if str(o.get("id")) == SINGLE_ID), None)
        return [m] if m else []

    params = {"limit": BATCH_SIZE}
    if FORCE_ALL: params["force"] = "1"
    if AUTO_MODE: params["auto"] = "1"
    try:
        r = requests.get(f"{FC_API_URL}/api/opportunites/actives",
                         headers={"Authorization": f"Bearer {FC_API_KEY}"},
                         params=params, timeout=30)
        if r.ok: return r.json().get("data", [])
    except Exception as e:
        logger.error("API fetch failed: %s", e)
    return []


def push_enrichment(opp_id: int, payload: dict, score: int) -> bool:
    """POST to FC API with retry on 503 (o2switch firewall throttling)."""
    body = {**payload, "enrichi_score": score,
            "apply_to_fiche": score >= AUTO_THRESHOLD}
    headers = {
        "Authorization": f"Bearer {FC_API_KEY}",
        "Content-Type":  "application/json",
        "Accept":        "application/json",
        "User-Agent":    "FCEnricher/1.0",
    }
    # Up to 3 attempts with backoff if firewall blocks
    for attempt in range(3):
        try:
            r = requests.post(f"{FC_API_URL}/api/opportunites/{opp_id}/enrich",
                              headers=headers, json=body, timeout=30)
            if r.status_code in (503, 429, 502):
                wait = 8 * (attempt + 1)
                logger.warning("Firewall %d for #%d — wait %ds (attempt %d)",
                               r.status_code, opp_id, wait, attempt + 1)
                time.sleep(wait)
                continue
            if not r.ok:
                logger.warning("Enrich PUT %d: %d %s", opp_id, r.status_code, r.text[:150])
            return r.ok
        except Exception as e:
            logger.warning("Enrich error %d: %s", opp_id, e)
            if attempt < 2: time.sleep(5)
    return False


# ── Main pipeline ───────────────────────────────────────────────────────────

def enrich_one(opp: dict) -> dict:
    opp_id = opp.get("id")
    url = normalize_url(opp.get("url") or opp.get("source_url") or "")
    titre = opp.get("titre", "")
    organisme = opp.get("organisme", "")
    logger.info("▶ #%s %s — %s", opp_id, titre[:55], url[:60] if url else "(no URL)")

    # URL discovery via DDG if missing or noise domain
    discovered_via_search = False
    if not url or not is_useful_domain(url):
        logger.info("   URL missing or noise domain → DDG search")
        new_url = find_official_url(titre, organisme)
        if new_url:
            url = new_url
            discovered_via_search = True
            logger.info("   ✓ Found URL: %s", url[:70])

    if not url:
        push_enrichment(opp_id, {"enrichi_status": "failed",
                                 "enrichi_meta": {"reason": "no_url_findable"}}, 0)
        return {"id": opp_id, "ok": False, "score": 0}

    # Step 1: Fetch main page
    status, html, final_url = fetch_page(url)

    # If fetch fails, try DDG-recovered URL
    if (status == 0 or status == 404 or not html) and not discovered_via_search:
        logger.info("   Main fetch failed (status %d) → DDG search", status)
        new_url = find_official_url(titre, organisme)
        if new_url and new_url != url:
            url = new_url
            status, html, final_url = fetch_page(url)
            discovered_via_search = True

    if status == 0 or status == 404 or not html:
        push_enrichment(opp_id, {"enrichi_status": "failed",
                                 "enrichi_meta": {"reason": f"fetch_failed_{status}"}}, 0)
        return {"id": opp_id, "ok": False, "score": 0}

    # Step 1b: Multi-page crawl — fetch up to 2 subpages and merge their text
    extra_texts = []
    sub_urls = follow_subpages(html, final_url, max_pages=2)
    for sub_url in sub_urls:
        sc, sub_html, _ = fetch_page(sub_url, timeout=12)
        if sc == 200 and sub_html:
            sub_text = extract_text(sub_html)
            if sub_text and len(sub_text) > 200:
                extra_texts.append(sub_text)
        time.sleep(0.5)

    # Step 2: Extract
    domain = urlparse(final_url).netloc
    text = extract_text(html)
    if extra_texts:
        text = text + "\n\n" + "\n\n".join(extra_texts)
    meta_desc = extract_meta_description(html)
    emails = extract_emails(text, base_domain=domain.replace("www.", ""))
    phones = extract_phones(text)
    deadlines = extract_deadlines(text)
    links = extract_links(html, final_url)

    # Step 3: Find sections
    doc_section = extract_section(text, SECTION_KEYWORDS["documents"])
    process_section = extract_section(text, SECTION_KEYWORDS["process"])
    eligibility_section = extract_section(text, SECTION_KEYWORDS["eligibility"])

    documents = parse_documents_list(doc_section)
    process_steps = []
    if process_section:
        # Parse numbered/bullet lines from process section
        for i, line in enumerate(process_section.split("\n"), 1):
            line = line.strip()
            if not line: continue
            if re.match(r"^(?:[-*•]|\d+[.)]\s)", line):
                step_text = re.sub(r"^(?:[-*•]\s*|\d+[.)]\s*)", "", line).strip()
                if 5 < len(step_text) < 300:
                    process_steps.append({
                        "etape": len(process_steps) + 1,
                        "titre": step_text[:100],
                        "description": step_text[:300],
                        "duree_estimee": None,
                    })
            if len(process_steps) >= 6: break

    # Step 4: Build payload
    description_courte = meta_desc[:400] or text[:400]
    description_longue = text[:5000] if len(text) > 300 else None

    payload = {
        "description_courte":      description_courte or None,
        "description_longue":      description_longue,
        "url":                     final_url,
        "source_url":              final_url,
        "email_contact":           emails[0] if emails else None,
        "telephone_contact":       phones[0] if phones else None,
        "url_candidature_directe": (links["apply"] or links["forms"] or [None])[0],
        "deadline":                deadlines[0] if deadlines else None,
        "prerequis":               eligibility_section[:1500] if eligibility_section else None,
        "documents_requis":        documents if documents else None,
        "processus_candidature":   process_steps if process_steps else None,
        "enrichi_status":          "enriched",
    }

    # Drop None values
    payload = {k: v for k, v in payload.items() if v not in (None, "", [])}

    # Step 5: Score
    score = score_confidence(payload)
    payload["enrichi_meta"] = {
        "provider":    "scrape_v2",
        "status":      status,
        "domain":      domain,
        "found_docs":  len(documents),
        "found_steps": len(process_steps),
        "subpages_crawled":  len(extra_texts),
        "url_via_search":    discovered_via_search,
        "scraped_at":  time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    success = push_enrichment(opp_id, payload, score)
    auto = score >= AUTO_THRESHOLD
    logger.info("  → score %d/100 · %s · %s",
                score, "✓ auto" if auto else "needs review",
                "saved" if success else "save FAIL")
    return {"id": opp_id, "ok": success, "score": score, "auto_applied": auto}


def main():
    if not (FC_API_URL and FC_API_KEY):
        logger.error("Missing FC_API_URL/FC_API_KEY"); sys.exit(1)

    logger.info("══════════════════════════════════════════════")
    logger.info("FC Scrape Enricher (no AI)")
    logger.info("Trafilatura: %s | Batch: %d | Auto mode: %s",
                "yes" if HAS_TRAFILATURA else "no (BS4 only)",
                BATCH_SIZE, AUTO_MODE)
    logger.info("══════════════════════════════════════════════")

    opps = fetch_opportunities()
    logger.info("Fetched %d opportunities", len(opps))
    if not opps: return

    results = []
    for opp in opps:
        try:
            results.append(enrich_one(opp))
        except Exception as e:
            logger.error("Error #%s: %s", opp.get("id"), e)
            results.append({"id": opp.get("id"), "ok": False, "score": 0})
        time.sleep(2.0)  # respect o2switch firewall

    total = len(results)
    ok = sum(1 for r in results if r.get("ok"))
    auto = sum(1 for r in results if r.get("auto_applied"))
    avg = sum(r["score"] for r in results) / max(total, 1)
    logger.info("══════════════════════════════════════════════")
    logger.info("Summary: %d processed | %d saved | %d auto-applied | avg %.0f",
                total, ok, auto, avg)


if __name__ == "__main__":
    main()
