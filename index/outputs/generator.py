"""CSV + JSON + XLSX with full traceability per data point."""
import csv, json, logging, math
from datetime import datetime
from pathlib import Path
from countries import COUNTRIES, ISO3_TO_INFO

logger = logging.getLogger(__name__)


def quarter_label():
    now = datetime.utcnow()
    return f"{now.year}-Q{(now.month - 1) // 3 + 1}"


def _get(cell, key="value"):
    if isinstance(cell, dict):
        return cell.get(key)
    return cell if key == "value" else None


def write_json(dims, raw, flags, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = []
    for iso, d in sorted(dims.items(), key=lambda x: x[1].get("rank_africa") or 999):
        info = ISO3_TO_INFO.get(iso, {})
        statuses = list(flags.get(iso, {}).values())
        exact = sum(1 for s in statuses if s == "exact")
        ratio = exact / max(len(statuses), 1)
        quality = "high" if ratio >= 0.85 else ("medium" if ratio >= 0.6 else ("low" if ratio >= 0.3 else "very_low"))

        # Enrich indicators with full metadata
        indicators = {}
        for k, v in raw.get(iso, {}).items():
            if isinstance(v, dict):
                indicators[k] = v
            else:
                indicators[k] = {"value": v}

        payload.append({
            "iso3":             iso,
            "country":          info.get("name", ""),
            "country_fr":       info.get("name_fr", info.get("name", "")),
            "region":           info.get("subregion", ""),
            "resilience_score": d.get("resilience_score"),
            "rank_africa":      d.get("rank_africa"),
            "fragility":        d.get("fragility"),
            "dimensions": {
                "x_fin": d.get("x_fin"), "x_dig": d.get("x_dig"),
                "x_ai":  d.get("x_ai"),  "x_gov": d.get("x_gov"),
                "x_mkt": d.get("x_mkt"),
            },
            "indicators":   indicators,
            "data_quality": quality,
            "last_updated": quarter_label(),
        })
    (out_dir / "financeculture_index.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2)
    )


def write_dimensions_csv(dims, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "financeculture_dimensions.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso3", "country", "subregion",
                    "x_fin", "x_dig", "x_ai", "x_gov", "x_mkt",
                    "R", "fragility", "resilience_score", "rank_africa"])
        for iso, d in sorted(dims.items(), key=lambda x: x[1].get("rank_africa") or 999):
            info = ISO3_TO_INFO.get(iso, {})
            w.writerow([iso, info.get("name", ""), info.get("subregion", ""),
                        d.get("x_fin"), d.get("x_dig"), d.get("x_ai"),
                        d.get("x_gov"), d.get("x_mkt"),
                        d.get("R"), d.get("fragility"),
                        d.get("resilience_score"), d.get("rank_africa")])


def write_raw_csv(raw, out_dir):
    """One CSV with all raw values, year, source URL per cell."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "financeculture_traceability.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso3", "country", "indicator", "value", "year",
                    "source", "source_url", "indicator_code",
                    "is_estimate", "method"])
        for iso, vals in raw.items():
            info = ISO3_TO_INFO.get(iso, {})
            for field, cell in vals.items():
                if not isinstance(cell, dict): continue
                w.writerow([iso, info.get("name", ""), field,
                            cell.get("value"), cell.get("year"),
                            cell.get("source", ""), cell.get("source_url", ""),
                            cell.get("indicator_code", ""),
                            cell.get("is_estimate", False),
                            cell.get("method", "")])


def write_xlsx(dims, raw, flags, norm_fields, out_dir):
    """Generate a comprehensive Excel report with multiple sheets."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    except ImportError:
        logger.warning("openpyxl not installed — skipping XLSX")
        return

    wb = Workbook()

    # ── Sheet 1: Rankings ─────────────────────────────────────────────────
    ws1 = wb.active
    ws1.title = "1. Classement"
    header_fill = PatternFill("solid", start_color="2C5241")
    header_font = Font(bold=True, color="FFFFFF", size=10)

    hdrs = ["Rang", "ISO3", "Pays", "Région", "Score (/100)", "R brut",
            "x_fin", "x_dig", "x_AI", "x_gov", "x_mkt", "Fragilité"]
    for col, h in enumerate(hdrs, 1):
        c = ws1.cell(1, col, h)
        c.fill = header_fill; c.font = header_font; c.alignment = Alignment(horizontal="center")

    for iso, d in sorted(dims.items(), key=lambda x: x[1].get("rank_africa") or 999):
        info = ISO3_TO_INFO.get(iso, {})
        row = ws1.max_row + 1
        ws1.cell(row, 1, d.get("rank_africa"))
        ws1.cell(row, 2, iso)
        ws1.cell(row, 3, info.get("name_fr", info.get("name", "")))
        ws1.cell(row, 4, info.get("subregion", ""))
        ws1.cell(row, 5, d.get("resilience_score"))
        ws1.cell(row, 6, d.get("R"))
        ws1.cell(row, 7, d.get("x_fin"))
        ws1.cell(row, 8, d.get("x_dig"))
        ws1.cell(row, 9, d.get("x_ai"))
        ws1.cell(row, 10, d.get("x_gov"))
        ws1.cell(row, 11, d.get("x_mkt"))
        ws1.cell(row, 12, d.get("fragility"))

    for col in "ABCDEFGHIJKL":
        ws1.column_dimensions[col].width = 13
    ws1.freeze_panes = "A2"

    # ── Sheet 2: Traceability — every value with source ──────────────────
    ws2 = wb.create_sheet("2. Traçabilité données")
    hdrs2 = ["Pays", "ISO3", "Indicateur", "Valeur", "Année", "Source",
             "URL source", "Code indicateur", "Estimation ?", "Méthode"]
    for col, h in enumerate(hdrs2, 1):
        c = ws2.cell(1, col, h)
        c.fill = header_fill; c.font = header_font
    for iso, vals in raw.items():
        info = ISO3_TO_INFO.get(iso, {})
        for field, cell in vals.items():
            if not isinstance(cell, dict): continue
            row = ws2.max_row + 1
            ws2.cell(row, 1, info.get("name_fr", info.get("name", "")))
            ws2.cell(row, 2, iso)
            ws2.cell(row, 3, field)
            ws2.cell(row, 4, cell.get("value"))
            ws2.cell(row, 5, cell.get("year"))
            ws2.cell(row, 6, cell.get("source", ""))
            url = cell.get("source_url", "")
            url_cell = ws2.cell(row, 7, url)
            if url:
                url_cell.hyperlink = url
                url_cell.font = Font(color="0563C1", underline="single", size=10)
            ws2.cell(row, 8, cell.get("indicator_code", ""))
            ws2.cell(row, 9, "Oui" if cell.get("is_estimate") else "Non")
            ws2.cell(row, 10, cell.get("method", ""))
    for col, w in zip("ABCDEFGHIJ", [20, 7, 30, 18, 8, 35, 50, 30, 11, 40]):
        ws2.column_dimensions[col].width = w
    ws2.freeze_panes = "A2"

    # ── Sheet 3: Formula breakdown ───────────────────────────────────────
    ws3 = wb.create_sheet("3. Détail des dimensions")
    hdrs3 = ["Pays", "ISO3", "Dimension", "Indicateur", "Valeur brute",
             "Valeur normalisée 0-1", "Poids", "Contribution"]
    for col, h in enumerate(hdrs3, 1):
        c = ws3.cell(1, col, h)
        c.fill = header_fill; c.font = header_font

    DIM_SPECS = {
        "x_fin": [("financial_inclusion",2.5),("remittances_pct_gdp",1.5),
                  ("has_national_icc_fund",1.5),("ratified_unesco_2005",0.5),
                  ("has_collective_management_society",1.0)],
        "x_dig": [("internet_penetration",3.0),("mobile_subscriptions",2.5),("broadband_fixed",1.5)],
        "x_ai":  [("oxford_ai_readiness_score",3.0),("oxford_government_score",1.5),
                  ("rd_gdp_ratio",1.0),("electricity_access",0.5)],
        "x_gov": [("rule_of_law",2.0),("government_effectiveness",1.5),("cpi_score",2.0),
                  ("wipo_ip_score",1.5),("ratified_unesco_2005",0.5),
                  ("has_collective_management_society",1.0)],
        "x_mkt": [("creative_goods_exports",2.0),("creative_services_exports",2.5),
                  ("wipo_gii_score",1.5),("gdp_growth_5yr_avg",1.0),
                  ("tourist_arrivals",0.5),("domestic_market_size_log",1.5)],
    }
    for iso, info_dict in sorted(ISO3_TO_INFO.items()):
        for dim, fields in DIM_SPECS.items():
            for field, weight in fields:
                raw_v = _get(raw.get(iso, {}).get(field))
                norm_v = norm_fields.get(field, {}).get(iso)
                contrib = (norm_v * weight) if norm_v is not None else None
                row = ws3.max_row + 1
                ws3.cell(row, 1, info_dict.get("name_fr", info_dict.get("name", "")))
                ws3.cell(row, 2, iso)
                ws3.cell(row, 3, dim)
                ws3.cell(row, 4, field)
                ws3.cell(row, 5, raw_v if raw_v is not None else "—")
                ws3.cell(row, 6, round(norm_v, 4) if norm_v else "—")
                ws3.cell(row, 7, weight)
                ws3.cell(row, 8, round(contrib, 4) if contrib else "—")
    for col, w in zip("ABCDEFGH", [20, 7, 8, 30, 18, 18, 9, 14]):
        ws3.column_dimensions[col].width = w
    ws3.freeze_panes = "A2"

    # ── Sheet 4: Methodology ─────────────────────────────────────────────
    ws4 = wb.create_sheet("4. Méthodologie")
    ws4["A1"] = "Indice de Résilience Financière des ICC Africaines"
    ws4["A1"].font = Font(bold=True, size=16)
    ws4.row_dimensions[1].height = 30

    method = [
        ("",""),
        ("Référence académique",""),
        ("Auteurs", "Dombou, D., Jekinnou, C., & Bassy, B."),
        ("Année", "2025"),
        ("Titre", "Rethinking financial sustainability for cultural and creative industries in the AI age: a theoretical model"),
        ("Revue", "BOHR International Journal of Finance and Market Research, Vol. 4, No. 1, pp. 72–82"),
        ("DOI", "10.54646/bijfmr.2025.35"),
        ("",""),
        ("Formule",""),
        ("Modèle", "R = x_fin^α · x_dig^β · (x_AI · x_gov)^γ · x_mkt^δ"),
        ("Édition 1 — élasticités", "α = β = γ = δ = 0.25 (poids égaux)"),
        ("Normalisation", "Min-max scaling sur l'ensemble des 54 pays africains"),
        ("Score final", "R normalisé × 100 sur 0–100"),
        ("",""),
        ("Dimensions",""),
        ("x_fin", "Mobilisation financière : inclusion bancaire, diaspora (rapatriements), fonds nationaux, UNESCO 2005, sociétés de gestion collective"),
        ("x_dig", "Infrastructure digitale : internet, mobile, haut débit"),
        ("x_AI",  "Préparation IA : AI Readiness Oxford, R&D, électricité"),
        ("x_gov", "Gouvernance : Rule of Law, Government Effectiveness, CPI, PI WIPO, cadre institutionnel"),
        ("x_mkt", "Échelle du marché créatif : exports UNCTAD, GII, croissance, tourisme, taille économie"),
        ("",""),
        ("Évolutions v2 (mai 2026)",""),
        ("→", "Retrait de proxies subjectifs (fc_opportunities_count, festivals estimés, programmes ICC subjectifs)"),
        ("→", "Ajout Government Effectiveness (WB WGI)"),
        ("→", "Ajout Remittances % PIB (proxy contribution diaspora)"),
        ("→", "Remplacement marché domestique par log10(GDP × pop) — transparent"),
        ("→", "Traçabilité par cellule : source + URL + année + estimation/mesure"),
    ]
    for i, (label, val) in enumerate(method, start=2):
        ws4.cell(i, 1, label).font = Font(bold=bool(label and not val))
        ws4.cell(i, 2, val).alignment = Alignment(wrap_text=True, vertical="top")
    ws4.column_dimensions["A"].width = 35
    ws4.column_dimensions["B"].width = 90

    out_dir.mkdir(parents=True, exist_ok=True)
    xlsx_path = out_dir / "financeculture_index.xlsx"
    wb.save(xlsx_path)
    logger.info("XLSX written : %s", xlsx_path)


def write_quality_csv(raw, flags, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "financeculture_data_quality_report.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso3", "country", "indicator", "status", "year",
                    "value", "source", "source_url"])
        for iso, fields in flags.items():
            info = ISO3_TO_INFO.get(iso, {})
            for field, status in fields.items():
                cell = raw.get(iso, {}).get(field, {})
                if not isinstance(cell, dict): cell = {}
                w.writerow([iso, info.get("name", ""), field, status,
                            cell.get("year"), cell.get("value"),
                            cell.get("source", ""), cell.get("source_url", "")])
