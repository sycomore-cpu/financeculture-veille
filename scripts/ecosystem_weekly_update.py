#!/usr/bin/env python3
"""
FC Ecosystem Weekly Update — mise à jour automatique hebdomadaire
Parcourt tous les pays "done" et met à jour leurs actualités + enrichit les acteurs sans données.
Tourne tous les lundis via le cron GitHub Actions.
"""
import json, logging, os, sys, time
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("eco-weekly")

FC_API_URL = os.environ.get("FC_API_URL", "https://financeculture.fr").rstrip("/")
FC_API_KEY = os.environ.get("FC_API_KEY", "")

HEADERS = {
    "Authorization": f"Bearer {FC_API_KEY}",
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": "FCEcoWeekly/1.0",
}

MAX_COUNTRIES_PER_RUN = 5    # pour ne pas dépasser le timeout 45min
DELAY_BETWEEN_COUNTRIES = 15  # secondes entre chaque pays

def get_countries_to_update() -> list:
    """Fetch countries with status 'done' or 'updating' — prioritize oldest updated."""
    try:
        r = requests.get(f"{FC_API_URL}/api/ecosysteme/countries",
                         headers=HEADERS, timeout=20)
        if r.ok:
            countries = r.json().get("data", [])
            # Filter: done or updating, sort by derniere_maj ASC (oldest first)
            to_update = [c for c in countries if c["statut"] in ("done", "updating")]
            to_update.sort(key=lambda c: c.get("derniere_maj") or "2000-01-01")
            return to_update[:MAX_COUNTRIES_PER_RUN]
    except Exception as e:
        logger.error("Failed to fetch countries: %s", e)
    return []


def trigger_news_for_country(pays_code: str, pays_nom: str):
    """Set country to updating and run news collection via the mapper script."""
    import subprocess, sys

    logger.info("Updating news for %s (%s)", pays_nom, pays_code)

    # Mark as updating
    requests.post(
        f"{FC_API_URL}/api/ecosysteme/countries/{pays_code}/status",
        headers=HEADERS,
        json={"statut": "updating"},
        timeout=10,
    )

    env = os.environ.copy()
    env.update({
        "PAYS_CODE":  pays_code,
        "PAYS_NOM":   pays_nom,
        "MODE":       "news",
        "AUTO_MODE":  "1",
    })

    result = subprocess.run(
        [sys.executable, "scripts/ecosystem_mapper.py"],
        env=env, timeout=300, capture_output=False,
    )

    # Mark back as done
    requests.post(
        f"{FC_API_URL}/api/ecosysteme/countries/{pays_code}/status",
        headers=HEADERS,
        json={"statut": "done"},
        timeout=10,
    )

    return result.returncode == 0


def main():
    if not (FC_API_URL and FC_API_KEY):
        logger.error("Credentials manquants"); sys.exit(1)

    logger.info("══ FC Ecosystem Weekly Update ══")

    countries = get_countries_to_update()
    if not countries:
        logger.info("Aucun pays à mettre à jour cette semaine.")
        return

    logger.info("Pays à mettre à jour : %s", [c["code"] for c in countries])

    success = 0
    for c in countries:
        ok = trigger_news_for_country(c["code"], c.get("nom_fr", c["code"]))
        if ok:
            success += 1
        time.sleep(DELAY_BETWEEN_COUNTRIES)

    logger.info("══ Terminé : %d/%d pays mis à jour ══", success, len(countries))


if __name__ == "__main__":
    main()
