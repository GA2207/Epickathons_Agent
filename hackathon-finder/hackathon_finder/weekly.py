"""Collecte hebdomadaire complète, lancée par le minuteur systemd.

Enchaîne : recherche web -> scrapers -> doublons évidents -> vérification -> export -> résumé.
En cas d'échec, envoie une alerte. Deux exécutions ne peuvent pas tourner en même temps.

Usage : .venv/bin/python -m hackathon_finder.weekly [--max-searches N] [--max-pages N]
"""

import argparse
import fcntl
import json
import os
import sys
import time
from datetime import date, datetime

import httpx

from . import agent, collect, dedup, export, publish, report, verify
from .config import load_settings
from .db import connect
from .notify import channels, escape, send

NETWORK_TRIES = 10
NETWORK_WAIT_SECONDS = 60
MAX_LISTED = 15


def wait_for_network() -> bool:
    """Au démarrage du PC, le réseau peut mettre un moment à arriver."""
    attempt = 0
    while attempt < NETWORK_TRIES:
        try:
            httpx.get("https://api.anthropic.com", timeout=10)
            return True
        except httpx.HTTPError:
            attempt += 1
            time.sleep(NETWORK_WAIT_SECONDS)
    return False


def short_date(value: str | None) -> str:
    return date.fromisoformat(value).strftime("%d/%m") if value else "?"


ACCESS = {"everyone": "ouvert à tous", "students": "étudiants", "advanced_only": "master/doctorat",
          "companies_only": "professionnels", "unknown": "accès non précisé"}


def event_line(e: dict) -> str:
    dates = short_date(e["start_date"])
    if e["end_date"] and e["end_date"] != e["start_date"]:
        dates += f"-{short_date(e['end_date'])}"
    place = "en ligne" if e["event_format"] == "online" else (e["city"] or "lieu ?")
    cost = e["cost_from_campus"]
    price = f"~{cost['total']} €" if cost else "coût à estimer"
    check = "✅ vérifié" if e["verification"] == "verified" else "⚠️ à vérifier"
    link = e["official_url"] or e["url"]
    return (f"• {dates} · {escape(place)} · <a href=\"{escape(link)}\">{escape(e['name'])}</a>"
            f" — {ACCESS.get(e['eligibility'], '?')} · {price} · {check}")


def summary(data: dict, started: datetime, results: dict, status: str) -> str:
    new = [e for e in data["events"] if e["first_seen"] >= started.isoformat(timespec="seconds")]
    to_check = sum(1 for e in data["events"] if e["verification"] != "verified")
    minutes = int((datetime.now() - started).total_seconds() // 60)
    cost = sum(r.get("cost", 0) for r in results.values())
    icon = {"ok": "✅", "warning": "⚠️"}[status]
    lines = [f"🤖 <b>Epickathons Agent</b> — collecte du {started:%d/%m/%Y}",
             f"{icon} terminée en {minutes // 60} h {minutes % 60:02d} · coût {cost:.2f} $"]
    if new:
        lines.append(f"\n🆕 <b>{len(new)} nouveau(x) hackathon(s)</b>")
        lines += [event_line(e) for e in new[:MAX_LISTED]]
        if len(new) > MAX_LISTED:
            lines.append(f"… et {len(new) - MAX_LISTED} autre(s)")
    else:
        lines.append("\nAucun nouveau hackathon cette semaine.")
    doubtful = results["dedup"]["doubtful"]
    if doubtful:
        lines.append(f"\n🔍 <b>{len(doubtful)} doublon(s) possible(s) à relire</b>")
        lines += ["• " + escape(" = ".join(g)) for g in doubtful]
    warnings = []
    if results["agent"]["budget_hit"] or results["verify"]["budget_hit"]:
        warnings.append("plafond de dépense atteint : collecte incomplète")
    if results["collect"]["failures"]:
        warnings.append("scrapers en panne : " + ", ".join(results["collect"]["failures"]))
    failures = results["agent"]["failures"] + results["verify"]["failures"]
    if failures:
        warnings.append(f"{failures} erreur(s) ponctuelle(s), voir le journal")
    if warnings:
        lines.append("\n⚠️ " + "\n⚠️ ".join(warnings))
    lines.append(f"\n📊 {len(data['events'])} hackathons à venir · {to_check} à vérifier"
                 f" · {data['hidden_count']} masqué(s)")
    return "\n".join(lines)


def notify(text: str, subject: str, attachments=None) -> None:
    if not channels():
        return
    errors = send(text, subject, attachments)
    for error in errors:
        print(f"notification impossible : {error}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="Collecte hebdomadaire")
    parser.add_argument("--max-searches", type=int, default=33)
    parser.add_argument("--max-pages", type=int, default=400)
    args = parser.parse_args()
    settings = load_settings()
    budget = float(os.getenv("WEEKLY_BUDGET_USD", "2"))

    lock_path = settings.db_path.with_name("weekly.lock")
    lock = open(lock_path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("une collecte tourne déjà : abandon")
        return 0

    started = datetime.now()
    print(f"===== collecte du {started:%Y-%m-%d %H:%M} =====")
    conn = connect(settings.db_path)
    with conn:
        run_id = conn.execute("INSERT INTO runs (started_at, status) VALUES (?, 'running')",
                              (started.isoformat(timespec="seconds"),)).lastrowid
    status = "failed"
    results: dict = {}
    try:
        if not wait_for_network():
            raise agent.FatalError("pas de connexion internet")
        results["agent"] = agent.run(args.max_searches, args.max_pages, budget * 0.75)
        results["collect"] = collect.run()
        results["dedup"] = dedup.run_auto()
        spent = results["agent"]["cost"] + results["dedup"]["cost"]
        results["verify"] = verify.run(budget=max(0.05, budget - spent))
        # Second passage : la vérification révèle des pages officielles communes.
        second = dedup.run_auto()
        results["dedup"] = {"merged": results["dedup"]["merged"] + second["merged"],
                            "doubtful": second["doubtful"],
                            "cost": results["dedup"]["cost"] + second["cost"]}
        problems = (results["agent"]["budget_hit"] or results["verify"]["budget_hit"]
                    or results["collect"]["failures"])
        status = "warning" if problems else "ok"
    except Exception as exc:                       # toute panne doit déclencher l'alerte
        message = f"{type(exc).__name__} : {exc}"[:500]
        print(f"ÉCHEC : {message}", file=sys.stderr)
        notify(f"🚨 <b>Epickathons Agent</b> — la collecte du {started:%d/%m} a échoué\n"
               f"{escape(message)}\n\nLa liste n'a pas été mise à jour. Journal : data/logs/weekly.log",
               "Epickathons Agent : échec de la collecte")
    finally:
        with conn:
            conn.execute("UPDATE runs SET finished_at = ?, status = ?, summary = ? WHERE id = ?",
                         (datetime.now().isoformat(timespec="seconds"), status,
                          json.dumps(results, default=str), run_id))
        export.write(conn, settings)               # la page affiche aussi un échec
    if status != "failed":
        data = json.loads(export.export_path(settings).read_text())
        text = summary(data, started, results, status)
        print(text)
        attachments = []
        try:
            attachments.append(report.build(data, report.report_path(settings)))
            text += "\n\n📄 Rapport PDF complet en pièce jointe."
        except Exception as exc:                   # le résumé part même si le PDF échoue
            print(f"rapport PDF impossible : {exc}", file=sys.stderr)
            text += "\n\n⚠️ Rapport PDF indisponible cette semaine."
        # Publication de la page web (désactivable : PUBLISH=0 dans .env).
        if os.getenv("PUBLISH", "1") != "0":
            try:
                print(f"page web : {publish.publish(settings)}")
            except Exception as exc:               # le résumé part même si la publication échoue
                print(f"publication impossible : {exc}", file=sys.stderr)
                text += "\n⚠️ Page web non mise à jour : " + escape(str(exc)[:200])
        notify(text, f"Epickathons Agent : collecte du {started:%d/%m}", attachments)
    conn.close()
    return 0 if status != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
