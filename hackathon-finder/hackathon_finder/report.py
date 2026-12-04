"""Rapport PDF des hackathons visibles, joint au résumé hebdomadaire.

Usage : .venv/bin/python -m hackathon_finder.report [--send]
"""

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .config import load_settings
from .export import export_path

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
ACCESS = {"everyone": "Ouvert à tous", "students": "Étudiants", "advanced_only": "Master / doctorat",
          "companies_only": "Professionnels", "unknown": "Non précisé"}
MODES = {"local": "bus/TER", "train": "train", "plane": "avion", "online": "en ligne"}
BLUE = colors.HexColor("#1f4e79")
LIGHT = colors.HexColor("#eef3f8")


def fonts() -> tuple[str, str]:
    """DejaVu gère tous les accents et symboles ; Helvetica en secours."""
    regular, bold = FONT_DIR / "DejaVuSans.ttf", FONT_DIR / "DejaVuSans-Bold.ttf"
    if regular.exists() and bold.exists():
        pdfmetrics.registerFont(TTFont("DejaVu", str(regular)))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(bold)))
        return "DejaVu", "DejaVu-Bold"
    return "Helvetica", "Helvetica-Bold"


def fr_date(value: str | None) -> str:
    return date.fromisoformat(value).strftime("%d/%m/%y") if value else "?"


def dates_of(e: dict) -> str:
    if e["end_date"] and e["end_date"] != e["start_date"]:
        return f"{fr_date(e['start_date'])}<br/>→ {fr_date(e['end_date'])}"
    return fr_date(e["start_date"])


def cost_of(e: dict) -> str:
    c = e["cost_from_campus"]
    if c is None:
        return "à estimer"
    if c["mode"] in ("online", "local"):
        return f"{c['total']} € ({MODES[c['mode']]})"
    text = f"<b>{c['total']} €</b><br/>{MODES[c['mode']]} {c['transport']} € + {c['nights']} nuit(s)"
    if c["train_alternative"] is not None:
        text += f"<br/><font size=6>train : {c['train_alternative']} €</font>"
    return text


def build(data: dict, path: Path) -> Path:
    regular, bold = fonts()
    base = ParagraphStyle("base", fontName=regular, fontSize=7.5, leading=9.5, alignment=TA_LEFT)
    head = ParagraphStyle("head", parent=base, fontName=bold, textColor=colors.white)
    title = ParagraphStyle("title", parent=base, fontName=bold, fontSize=16, leading=20, textColor=BLUE)
    small = ParagraphStyle("small", parent=base, fontSize=7, leading=9, textColor=colors.HexColor("#555555"))

    events = data["events"]
    verified = sum(1 for e in events if e["verification"] == "verified")
    generated = datetime.fromisoformat(data["generated_at"])
    story = [
        Paragraph("Hackathons en France — Epickathons Agent", title),
        Paragraph(f"Liste au {generated:%d/%m/%Y à %H:%M} · {len(events)} hackathons à venir · "
                  f"{verified} vérifiés sur le site de l'organisateur · "
                  f"{data['hidden_count']} masqués (réservés à une autre école ou hors sujet)", base),
        Paragraph(f"Coût estimé depuis {xml_escape(data['campus'])} : "
                  f"{xml_escape(data['cost_note'][:1].lower() + data['cost_note'][1:])}", small),
        Spacer(1, 4 * mm),
    ]
    header = ["Dates", "Lieu", "Hackathon", "Accès", "Coût estimé", "Inscription avant", "Statut"]
    rows = [[Paragraph(h, head) for h in header]]
    i = 0
    while i < len(events):
        e = events[i]
        i += 1
        link = xml_escape(e["official_url"] or e["url"], {'"': "&quot;"})
        name = f'<a href="{link}" color="#1f4e79"><u>{xml_escape(e["name"])}</u></a>'
        if e["theme"]:
            name += f"<br/><font size=6.5 color='#555555'>{xml_escape(e['theme'][:90])}</font>"
        place = "En ligne" if e["event_format"] == "online" else xml_escape(e["city"] or "?")
        if e["event_format"] == "hybrid":
            place += " (hybride)"
        status = "Vérifié" if e["verification"] == "verified" else "<font color='#b45309'>À vérifier</font>"
        rows.append([
            Paragraph(dates_of(e), base), Paragraph(place, base), Paragraph(name, base),
            Paragraph(ACCESS.get(e["eligibility"], "?"), base), Paragraph(cost_of(e), base),
            Paragraph(fr_date(e["registration_deadline"]) if e["registration_deadline"] else "—", base),
            Paragraph(status, base),
        ])
    widths = [w * mm for w in (22, 30, 92, 26, 40, 22, 20)]
    table = Table(rows, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c8d3df")),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    r = 2
    while r < len(rows):
        style.append(("BACKGROUND", (0, r), (-1, r), LIGHT))
        r += 2
    table.setStyle(TableStyle(style))
    story += [table, Spacer(1, 4 * mm), Paragraph(
        "« Vérifié » : les dates ont été retrouvées mot pour mot sur la page de l'organisateur. "
        "« À vérifier » : aucune page officielle trouvée, informations issues d'un site tiers. "
        "Les conditions d'accès sont à relire avant toute inscription. Les noms sont des liens cliquables.",
        small)]

    def footer(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont(regular, 7)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(12 * mm, 7 * mm, "Epickathons Agent — prototype, liste générée automatiquement")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 7 * mm, f"page {doc.page}")
        canvas.restoreState()

    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=13 * mm,
                            title="Hackathons en France", author="Epickathons Agent")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return path


def report_path(settings) -> Path:
    return export_path(settings).parent / f"rapport-hackathons-{date.today():%Y-%m-%d}.pdf"


def main() -> int:
    from .notify import send
    parser = argparse.ArgumentParser(description="Rapport PDF")
    parser.add_argument("--send", action="store_true", help="l'envoyer aussi sur Telegram et par mail")
    args = parser.parse_args()
    settings = load_settings()
    data = json.loads(export_path(settings).read_text())
    path = build(data, report_path(settings))
    print(f"Rapport : {path}")
    if args.send:
        errors = send(f"📄 <b>Epickathons Agent</b> — rapport PDF : {len(data['events'])} hackathons à venir",
                      "Epickathons Agent : rapport PDF des hackathons", [path])
        for error in errors:
            print(f"ERREUR {error}", file=sys.stderr)
        return 1 if errors else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
