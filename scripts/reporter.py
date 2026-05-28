"""
Reporter: builds Excel report and sends digest email via Resend.
"""
import base64
import io
import logging
import os
from datetime import datetime

import openpyxl
from openpyxl.styles import Font, PatternFill
import requests

logger = logging.getLogger(__name__)

RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
REPORT_EMAIL   = os.environ.get("REPORT_EMAIL", "dany.dombou@gmail.com")


def build_excel(results: dict) -> bytes:
    wb  = openpyxl.Workbook()
    ws  = wb.active
    ws.title = "Résumé"

    hf  = Font(bold=True, color="FFFFFF")
    hfill = PatternFill("solid", fgColor="1A3A5C")

    ws["A1"] = "Finance Culture — Veille Opportunités"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Rapport du {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    ws.append([])
    ws.append(["Métriques", "Valeur"])
    for cell in ws[ws.max_row]:
        cell.font = hf; cell.fill = hfill

    for label, key in [
        ("Sources analysées",           "sources_count"),
        ("Opportunités trouvées",        "raw_count"),
        ("Doublons écartés",             "duplicates_count"),
        ("Auto-importées (≥90%)",        "auto_imported"),
        ("En attente de validation",     "pending_count"),
        ("Erreurs",                      "errors_count"),
    ]:
        ws.append([label, results.get(key, 0)])

    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["B"].width = 15

    if results.get("new_opps"):
        ws2 = wb.create_sheet("Nouvelles Opportunités")
        hdrs = ["Titre","Organisme","Type","Pays","Deadline","Montant","Confiance %","URL","Statut"]
        ws2.append(hdrs)
        for cell in ws2[1]:
            cell.font = hf; cell.fill = hfill
        for opp in results["new_opps"]:
            ws2.append([
                opp.get("titre",""), opp.get("organisme",""), opp.get("type",""),
                ", ".join(opp.get("pays_eligibles",[])), opp.get("deadline",""),
                opp.get("montant_raw",""), opp.get("confidence_score",0),
                opp.get("lien_externe",""),
                "Auto-importé" if opp.get("confidence_score",0) >= 90 else "En attente",
            ])
        for col in ["A","B","E","H"]:
            ws2.column_dimensions[col].width = 35

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def send_report(results: dict) -> bool:
    if not RESEND_API_KEY:
        logger.warning("RESEND_API_KEY not set — skipping email")
        return False

    excel_b64 = base64.b64encode(build_excel(results)).decode()
    date_str  = datetime.now().strftime("%d/%m/%Y")

    html = f"""<h2>Finance Culture — Veille</h2>
<p><strong>{date_str}</strong></p>
<table border="1" cellpadding="8" style="border-collapse:collapse">
  <tr><td>Sources analysées</td><td><b>{results.get('sources_count',0)}</b></td></tr>
  <tr><td>Opportunités détectées</td><td><b>{results.get('raw_count',0)}</b></td></tr>
  <tr><td>Doublons écartés</td><td>{results.get('duplicates_count',0)}</td></tr>
  <tr style="background:#d4edda"><td>Auto-importées (≥90%)</td><td><b>{results.get('auto_imported',0)}</b></td></tr>
  <tr style="background:#fff3cd"><td>En attente validation</td><td><b>{results.get('pending_count',0)}</b></td></tr>
  <tr><td>Erreurs</td><td>{results.get('errors_count',0)}</td></tr>
</table>
<p><a href="https://financeculture.fr/admin/opportunites">→ Admin FinanceCulture</a></p>"""

    payload = {
        "from": "veille@financeculture.fr",
        "to":   [REPORT_EMAIL],
        "subject": f"[FC Veille] {results.get('auto_imported',0)} auto-importées, {results.get('pending_count',0)} en attente — {date_str}",
        "html": html,
        "attachments": [{"filename": f"veille_fc_{datetime.now().strftime('%Y%m%d')}.xlsx",
                         "content": excel_b64}],
    }

    try:
        resp = requests.post("https://api.resend.com/emails",
                             headers={"Authorization": f"Bearer {RESEND_API_KEY}",
                                      "Content-Type": "application/json"},
                             json=payload, timeout=30)
        resp.raise_for_status()
        logger.info(f"Report sent to {REPORT_EMAIL}")
        return True
    except Exception as e:
        logger.error(f"Failed to send report: {e}")
        return False
