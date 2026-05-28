# Finance Culture — Veille Opportunités

Système automatisé de veille pour trouver et importer des opportunités de financement pour les industries créatives africaines.

## Architecture

```
scripts/
  veille.py       # Orchestrateur principal (scrape → enrich → dedup → import → report)
  scraper.py      # Scraping BeautifulSoup + trafilatura
  enricher.py     # Extraction règles-based (dateparser, regex) — pas d'IA
  deduplicator.py # Fuzzy matching (thefuzz) contre la base existante
  importer.py     # POST vers l'API Laravel Finance Culture
  reporter.py     # Rapport Excel + email Resend
  discoverer.py   # Découverte mensuelle de nouvelles sources

sources/
  tier1_international.yaml   # Sources internationales/panafricaines
  tier2_senegal.yaml         # Sources Sénégal
  tier2_cdi.yaml             # Sources Côte d'Ivoire
  tier2_maroc.yaml           # Sources Maroc

ecosystem/
  senegal.yaml    # Carte des acteurs culturels Sénégal
  cdi.yaml        # Carte des acteurs culturels Côte d'Ivoire
  maroc.yaml      # Carte des acteurs culturels Maroc

config/
  keywords.yaml   # Mots-clés pour la classification
```

## Fréquence

- **Veille** : lundi + jeudi à 6h UTC
- **Discovery** : 1er du mois à 8h UTC

## Secrets GitHub requis

| Secret | Description |
|--------|-------------|
| `FC_API_URL` | URL de base Laravel (ex: https://financeculture.fr) |
| `FC_API_KEY` | Clé API Bearer pour l'import |
| `RESEND_API_KEY` | Clé API Resend pour l'envoi des rapports |
| `REPORT_EMAIL` | Adresse email du rapport (ex: dany.dombou@gmail.com) |

## Seuil d'auto-import

- Score **≥ 90** → importé automatiquement
- Score **< 90** → mis en file d'attente avec statut `pending` (validation manuelle dans l'admin)

## API Laravel requise

Endpoints à créer dans Finance Culture :

```
GET  /api/opportunites/sync        # Liste les opportunités existantes (pour dédup)
POST /api/opportunites/import      # Importe une opportunité
POST /api/opportunites/{id}/enrich # Met à jour avec infos supplémentaires
```
