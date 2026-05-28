"""
Importer: sends enriched opportunities to the Laravel API.
"""
import logging
import os
import requests

logger = logging.getLogger(__name__)

FC_API_URL = os.environ.get("FC_API_URL", "https://financeculture.fr")
FC_API_KEY = os.environ.get("FC_API_KEY", "")


def _headers():
    return {
        "Authorization": f"Bearer {FC_API_KEY}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def get_existing_opportunities() -> list:
    """Fetch existing opportunities from API for deduplication."""
    try:
        resp = requests.get(f"{FC_API_URL}/api/opportunites/sync",
                            headers=_headers(), timeout=30)
        resp.raise_for_status()
        return resp.json().get("data", [])
    except Exception as e:
        logger.error(f"Failed to fetch existing opportunities: {e}")
        return []


def import_opportunity(opp: dict) -> dict:
    """Import a single opportunity. Returns result dict."""
    try:
        resp = requests.post(f"{FC_API_URL}/api/opportunites/import",
                             headers=_headers(), json=opp, timeout=30)
        resp.raise_for_status()
        return {"success": True, "data": resp.json()}
    except requests.exceptions.HTTPError as e:
        return {"success": False, "error": str(e),
                "response": e.response.text if e.response else ""}
    except Exception as e:
        return {"success": False, "error": str(e)}


def import_batch(opps: list) -> dict:
    """Import a list of opportunities. Returns summary."""
    results = {"imported": [], "failed": []}
    for opp in opps:
        r = import_opportunity(opp)
        if r["success"]:
            results["imported"].append(opp.get("titre", "?"))
        else:
            results["failed"].append({"titre": opp.get("titre", "?"),
                                       "error": r.get("error", "")})
    return results
