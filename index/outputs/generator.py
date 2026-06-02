"""CSV + JSON + XLSX with full traceability AND live Excel formulas."""
import csv, json, logging, math
from datetime import datetime
from pathlib import Path
from countries import COUNTRIES, ISO3_TO_INFO

logger = logging.getLogger(__name__)

# Elasticities used in v4 calculator (NotebookLM documentary review)
ALPHA = 0.35  # x_fin
BETA  = 0.20  # x_dig
GAMMA = 0.25  # x_AI · x_gov
DELTA = 0.20  # x_mkt


def quarter_label():
    now = datetime.utcnow()
    return f"{now.year}-Q{(now.month - 1) // 3 + 1}"


def _get(cell, key="value"):
    if isinstance(cell, dict): return cell.get(key)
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
        indicators = {k: (v if isinstance(v, dict) else {"value": v})
                      for k, v in raw.get(iso, {}).items()}
        payload.append({
            "iso3": iso, "country": info.get("name", ""),
            "country_fr": info.get("name_fr", info.get("name", "")),
            "region": info.get("subregion", ""),
            "resilience_score": d.get("resilience_score"),
            "rank_africa": d.get("rank_africa"),
            "fragility": d.get("fragility"),
            "dimensions": {k: d.get(k) for k in ("x_fin","x_dig","x_ai","x_gov","x_mkt")},
            "indicators": indicators,
            "data_quality": quality,
            "last_updated": quarter_label(),
        })
    (out_dir / "financeculture_index.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2))


def write_dimensions_csv(dims, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "financeculture_dimensions.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso3","country","subregion","x_fin","x_dig","x_ai","x_gov","x_mkt",
                    "R","fragility","resilience_score","rank_africa"])
        for iso, d in sorted(dims.items(), key=lambda x: x[1].get("rank_africa") or 999):
            info = ISO3_TO_INFO.get(iso, {})
            w.writerow([iso, info.get("name",""), info.get("subregion",""),
                        d.get("x_fin"), d.get("x_dig"), d.get("x_ai"),
                        d.get("x_gov"), d.get("x_mkt"),
                        d.get("R"), d.get("fragility"),
                        d.get("resilience_score"), d.get("rank_africa")])


def write_raw_csv(raw, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "financeculture_traceability.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso3","country","indicator","value","year","source",
                    "source_url","indicator_code","is_estimate","method"])
        for iso, vals in raw.items():
            info = ISO3_TO_INFO.get(iso, {})
            for field, cell in vals.items():
                if not isinstance(cell, dict): continue
                w.writerow([iso, info.get("name",""), field,
                            cell.get("value"), cell.get("year"),
                            cell.get("source",""), cell.get("source_url",""),
                            cell.get("indicator_code",""),
                            cell.get("is_estimate", False),
                            cell.get("method","")])


def write_xlsx(dims, raw, flags, norm_fields, out_dir):
    """Generate Excel with LIVE formulas for x_fin/x_dig/x_AI/x_gov/x_mkt and R."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
    except ImportError:
        logger.warning("openpyxl not installed")
        return

    wb = Workbook()
    header_fill = PatternFill("solid", start_color="2C5241")
    header_font = Font(bold=True, color="FFFFFF", size=10)
    formula_font = Font(color="0070C0", italic=True)
    weight_fill = PatternFill("solid", start_color="FFF8E8")

    # Dimension specs (must match calculator.py)
    DIM_SPECS = {
        "x_fin": ([("financial_inclusion",2.5),("remittances_pct_gdp",1.5),
                   ("has_national_icc_fund",1.5),("ratified_unesco_2005",0.5),
                   ("has_collective_management_society",1.0)], 7.0),
        "x_dig": ([("internet_penetration",3.0),("mobile_subscriptions",2.5),
                   ("broadband_fixed",1.5)], 7.0),
        "x_ai":  ([("oxford_ai_readiness_score",3.0),("oxford_government_score",1.5),
                   ("rd_gdp_ratio",1.0),("electricity_access",0.5)], 6.0),
        "x_gov": ([("heritage_rule_of_law_proxy",3.0),("heritage_government_integrity",2.5),
                   ("cpi_score",2.0),("wipo_ip_score",1.5),
                   ("ratified_unesco_2005",0.5),("has_collective_management_society",1.0)], 10.5),
        "x_mkt": ([("creative_goods_exports",2.0),("creative_services_exports",2.5),
                   ("wipo_gii_score",1.5),("gdp_growth_5yr_avg",1.0),
                   ("tourist_arrivals",0.5),("domestic_market_size_log",1.5)], 9.0),
    }

    # ── Sheet 1: Classement ──────────────────────────────────────────────
    ws1 = wb.active
    ws1.title = "1. Classement"
    hdrs = ["Rang","ISO3","Pays","Région","Score (/100)","R brut",
            "x_fin","x_dig","x_AI","x_gov","x_mkt","Fragilité"]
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
        ws1.cell(row, 7, d.get("x_fin")); ws1.cell(row, 8, d.get("x_dig"))
        ws1.cell(row, 9, d.get("x_ai")); ws1.cell(row, 10, d.get("x_gov"))
        ws1.cell(row, 11, d.get("x_mkt")); ws1.cell(row, 12, d.get("fragility"))
    for col in "ABCDEFGHIJKL":
        ws1.column_dimensions[col].width = 13
    ws1.freeze_panes = "A2"

    # ── Sheet 2: Traçabilité (full data) ────────────────────────────────
    ws2 = wb.create_sheet("2. Traçabilité données")
    hdrs2 = ["Pays","ISO3","Indicateur","Valeur","Année","Source",
             "URL source","Code indicateur","Estimation ?","Méthode"]
    for col, h in enumerate(hdrs2, 1):
        c = ws2.cell(1, col, h); c.fill = header_fill; c.font = header_font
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
            uc = ws2.cell(row, 7, url)
            if url:
                uc.hyperlink = url
                uc.font = Font(color="0563C1", underline="single", size=10)
            ws2.cell(row, 8, cell.get("indicator_code", ""))
            ws2.cell(row, 9, "Oui" if cell.get("is_estimate") else "Non")
            ws2.cell(row, 10, cell.get("method", ""))
    for col, w in zip("ABCDEFGHIJ", [20, 7, 30, 18, 8, 35, 50, 30, 11, 40]):
        ws2.column_dimensions[col].width = w
    ws2.freeze_panes = "A2"

    # ── Sheet 3: Détail dimensions avec FORMULES vivantes ───────────────
    ws3 = wb.create_sheet("3. Calcul des dimensions")
    ws3["A1"] = "Détail des calculs — chaque ligne montre la contribution d'un indicateur à sa dimension."
    ws3["A1"].font = Font(bold=True, size=12)
    ws3.merge_cells("A1:J1")

    headers3 = ["Pays","ISO3","Dimension","Indicateur","Valeur brute",
                "Normalisé 0-1","Poids","Contribution (=Normalisé × Poids)"]
    for col, h in enumerate(headers3, 1):
        c = ws3.cell(3, col, h); c.fill = header_fill; c.font = header_font

    # New columns: add Statut (mesuré/imputé) + show real value used
    headers3 = ["Pays","ISO3","Dimension","Indicateur","Valeur brute mesurée",
                "Statut donnée","Valeur utilisée","Normalisé 0-1","Poids",
                "Contribution (=Normalisé × Poids)"]
    # Re-write headers
    for col, h in enumerate(headers3, 1):
        c = ws3.cell(3, col, h); c.fill = header_fill; c.font = header_font

    imputed_fill = PatternFill("solid", start_color="FFF8E8")
    measured_fill = PatternFill("solid", start_color="EAF2EE")

    current_row = 4
    for iso in sorted(ISO3_TO_INFO.keys()):
        info = ISO3_TO_INFO[iso]
        for dim, (fields, divisor) in DIM_SPECS.items():
            for field, weight in fields:
                cell_data = raw.get(iso, {}).get(field, {})
                # ORIGINAL measured value (None if was imputed)
                if isinstance(cell_data, dict) and "value_original" in cell_data:
                    raw_v = cell_data["value_original"]   # None when source missing
                else:
                    raw_v = _get(cell_data)
                norm_v = norm_fields.get(field, {}).get(iso)
                status = flags.get(iso, {}).get(field, "unknown")
                ws3.cell(current_row, 1, info.get("name_fr", info.get("name", "")))
                ws3.cell(current_row, 2, iso)
                ws3.cell(current_row, 3, dim)
                ws3.cell(current_row, 4, field)
                # Col E: original raw measure (or "—" if missing)
                ws3.cell(current_row, 5, raw_v if raw_v is not None else "—")
                # Col F: Statut donnée
                status_labels = {
                    "exact": "Mesuré",
                    "imputed": "Imputé (médiane régionale)",
                    "imputed_continental": "Imputé (médiane continentale)",
                    "missing": "Manquant",
                }
                status_cell = ws3.cell(current_row, 6, status_labels.get(status, status))
                if status == "exact":
                    status_cell.fill = measured_fill
                elif status in ("imputed", "imputed_continental"):
                    status_cell.fill = imputed_fill
                # Col G: actual value used in calculation (incl. imputed)
                used_v = cell_data.get("value") if isinstance(cell_data, dict) else cell_data
                ws3.cell(current_row, 7, round(used_v, 3) if used_v is not None else "—")
                # Col H: normalised
                ws3.cell(current_row, 8, round(norm_v, 4) if norm_v is not None else "—")
                # Col I: weight
                ws3.cell(current_row, 9, weight)
                # Col J: contribution = H × I (live formula)
                contrib_cell = ws3.cell(current_row, 10)
                if norm_v is not None:
                    contrib_cell.value = f"=H{current_row}*I{current_row}"
                    contrib_cell.font = formula_font
                else:
                    contrib_cell.value = "—"
                current_row += 1
    for col, w in zip("ABCDEFGHIJ", [20, 7, 9, 32, 18, 24, 14, 13, 9, 22]):
        ws3.column_dimensions[col].width = w
    ws3.freeze_panes = "A4"

    # ── Sheet 4: Synthèse des dimensions par pays + formules R ──────────
    ws4 = wb.create_sheet("4. Formules R par pays")
    ws4["A1"] = ("Formule du modèle Dombou, Jekinnou & Bassy (2025) :  "
                 f"R = x_fin^{ALPHA} · x_dig^{BETA} · (x_AI · x_gov)^{GAMMA} · x_mkt^{DELTA}")
    ws4["A1"].font = Font(bold=True, size=11)
    ws4.merge_cells("A1:K1")

    hdrs4 = ["Rang","ISO3","Pays","x_fin","x_dig","x_AI","x_gov","x_mkt",
             "R (formule)","R (recalc Python)","Vérif"]
    for col, h in enumerate(hdrs4, 1):
        c = ws4.cell(3, col, h); c.fill = header_fill; c.font = header_font

    sorted_dims = sorted(dims.items(), key=lambda x: x[1].get("rank_africa") or 999)
    for i, (iso, d) in enumerate(sorted_dims, start=4):
        info = ISO3_TO_INFO.get(iso, {})
        ws4.cell(i, 1, d.get("rank_africa"))
        ws4.cell(i, 2, iso)
        ws4.cell(i, 3, info.get("name_fr", info.get("name", "")))
        ws4.cell(i, 4, d.get("x_fin"))
        ws4.cell(i, 5, d.get("x_dig"))
        ws4.cell(i, 6, d.get("x_ai"))
        ws4.cell(i, 7, d.get("x_gov"))
        ws4.cell(i, 8, d.get("x_mkt"))
        # FORMULE VIVANTE : R = x_fin^α × x_dig^β × (x_AI × x_gov)^γ × x_mkt^δ
        r_cell = ws4.cell(i, 9)
        r_cell.value = (f"=MAX(D{i},0.001)^{ALPHA}*"
                        f"MAX(E{i},0.001)^{BETA}*"
                        f"(MAX(F{i},0.001)*MAX(G{i},0.001))^{GAMMA}*"
                        f"MAX(H{i},0.001)^{DELTA}")
        r_cell.font = formula_font
        ws4.cell(i, 10, d.get("R"))
        # Vérif : |R_formule - R_python| < 0.001 ?
        ws4.cell(i, 11).value = f'=IF(ABS(I{i}-J{i})<0.001,"OK","ERREUR")'
    for col, w in zip("ABCDEFGHIJK", [6, 7, 25, 9, 9, 9, 9, 9, 14, 14, 10]):
        ws4.column_dimensions[col].width = w
    ws4.freeze_panes = "A4"

    # ── Sheet 5: Méthodologie + élasticités ─────────────────────────────
    ws5 = wb.create_sheet("5. Méthodologie")
    ws5["A1"] = "Indice de Résilience Financière des ICC Africaines — Édition 1"
    ws5["A1"].font = Font(bold=True, size=16)
    ws5.row_dimensions[1].height = 30

    method = [
        ("",""),
        ("Référence académique",""),
        ("Auteurs", "Dombou, D., Jekinnou, C., & Bassy, B."),
        ("Année", "2025"),
        ("Titre", "Rethinking financial sustainability for cultural and creative industries in the AI age: a theoretical model"),
        ("Revue", "BOHR International Journal of Finance and Market Research, Vol. 4, No. 1, pp. 72–82"),
        ("DOI", "10.54646/bijfmr.2025.35"),
        ("",""),
        ("Formule du modèle",""),
        ("Équation", f"R = x_fin^α · x_dig^β · (x_AI · x_gov)^γ · x_mkt^δ"),
        ("α (alpha)  — x_fin", ALPHA),
        ("β (beta)   — x_dig", BETA),
        ("γ (gamma)  — x_AI · x_gov", GAMMA),
        ("δ (delta)  — x_mkt", DELTA),
        ("Vérification somme", f"=K11+K12+K13+K14"),  # live formula sum
        ("Normalisation", "Min-max scaling sur l'ensemble des 54 pays africains"),
        ("Score final", "R normalisé × 100 sur 0–100"),
        ("",""),
        ("Calibration des élasticités (édition 1)",""),
        ("Méthode", "Revue documentaire avec NotebookLM sur corpus ICC Afrique (rapports, études, monographies)"),
        ("α = 0.35", "Goulot d'étranglement n°1 — 63 % des entreprises ICC citent l'accès au financement comme contrainte principale"),
        ("β = 0.20", "Fort pouvoir de distribution (smartphones, streaming) mais entravé par les coûts data élevés et la fracture rurale"),
        ("γ = 0.25", "Prérequis légal absolu : sans cadre PI/droits d'auteur, les fonds restent inefficaces"),
        ("δ = 0.20", "Potentiel démographique ZLECAf mais part Afrique export = 2.9 % (forte atomisation des acteurs)"),
        ("",""),
        ("Dimensions et indicateurs",""),
        ("x_fin (Mobilisation financière)", "Inclusion bancaire (WB Findex), rapatriements diaspora (% PIB), fonds national ICC (binaire), UNESCO 2005 (binaire), gestion collective (CISAC)"),
        ("x_dig (Infrastructure digitale)", "Internet (% pop, WB), abonnements mobile (/100, WB), haut débit fixe (/100, WB)"),
        ("x_AI (Préparation IA)", "AI Readiness Score (Oxford GAIR 2024), Government pillar (Oxford), R&D (% PIB, WB), accès électricité (WB)"),
        ("x_gov (Gouvernance & droits)", "Property Rights + Judicial Effectiveness moy. (Heritage 2026), Government Integrity (Heritage 2026), CPI (TI 2024), Score PI (WIPO GII 2024), UNESCO 2005, gestion collective"),
        ("x_mkt (Échelle du marché)", "Exports biens créatifs (UNCTAD 2022), exports services créatifs (UNCTAD), GII (WIPO 2024), croissance PIB 5 ans (WB), arrivées touristes (WB), log10(PIB × population)"),
        ("",""),
        ("Notes v4 (mai 2026)",""),
        ("→", "Codes WB WGI (RL.EST, GE.EST) archivés par WB — remplacés intégralement par les sous-piliers Heritage Foundation 2026 (PR, JE, GI)"),
        ("→", "Élasticités calibrées par revue documentaire NotebookLM (édition 1) au lieu de poids égaux 0.25"),
        ("→", "Traçabilité par cellule : chaque indicateur a sa source, son URL, son année et son code dans la feuille 'Traçabilité données'"),
        ("→", "Formules R vivantes : feuille 'Formules R par pays' permet de recalculer R en modifiant x_fin/x_dig/x_AI/x_gov/x_mkt"),
        ("→", "Vérification automatique : colonne 'Vérif' (feuille 4) montre OK si R formule = R Python à 1 millième près"),
    ]
    for i, (label, val) in enumerate(method, start=2):
        ws5.cell(i, 1, label).font = Font(bold=bool(label and (val == "" or label.startswith(("α","β","γ","δ","Référence","Formule","Calibration","Dimensions","Notes")))))
        cell = ws5.cell(i, 2)
        if isinstance(val, str) and val.startswith("="):
            cell.value = val
            cell.font = formula_font
        else:
            cell.value = val
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws5.column_dimensions["A"].width = 38
    ws5.column_dimensions["B"].width = 90

    # Highlight elasticity rows
    for r in [11, 12, 13, 14, 15]:
        ws5.cell(r, 2).fill = weight_fill

    out_dir.mkdir(parents=True, exist_ok=True)
    xlsx_path = out_dir / "financeculture_index.xlsx"
    wb.save(xlsx_path)
    logger.info("XLSX written : %s", xlsx_path)


def write_quality_csv(raw, flags, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "financeculture_data_quality_report.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["iso3","country","indicator","status","year","value","source","source_url"])
        for iso, fields in flags.items():
            info = ISO3_TO_INFO.get(iso, {})
            for field, status in fields.items():
                cell = raw.get(iso, {}).get(field, {})
                if not isinstance(cell, dict): cell = {}
                w.writerow([iso, info.get("name",""), field, status,
                            cell.get("year"), cell.get("value"),
                            cell.get("source",""), cell.get("source_url","")])
