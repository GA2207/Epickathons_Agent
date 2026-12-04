"""Export JSON des hackathons visibles, lu par la page web.

Usage : .venv/bin/python -m hackathon_finder.export
"""

import json
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

from .config import Settings, load_settings
from .db import VISIBLE_SQL, connect
from .models import EventFormat, Hackathon
from .travel import estimate, geocode

FIELDS = ["id", "name", "url", "official_url", "start_date", "end_date", "registration_deadline",
          "city", "event_format", "eligibility", "eligibility_quote", "registration_fee",
          "theme", "description", "verification", "first_seen"]


def export_path(settings: Settings) -> Path:
    return settings.db_path.parent / "export" / "hackathons.json"


def visible_rows(conn: sqlite3.Connection, today: date) -> list[sqlite3.Row]:
    return conn.execute(
        f"SELECT * FROM hackathons WHERE {VISIBLE_SQL} ORDER BY start_date IS NULL, start_date",
        (today.isoformat(),),
    ).fetchall()


def cost_of(conn: sqlite3.Connection, row: sqlite3.Row, settings: Settings) -> dict | None:
    h = Hackathon(
        name=row["name"], url=row["url"], source="db", city=row["city"],
        start_date=date.fromisoformat(row["start_date"]) if row["start_date"] else None,
        end_date=date.fromisoformat(row["end_date"]) if row["end_date"] else None,
        event_format=EventFormat(row["event_format"]),
    )
    place = geocode(conn, row["city"]) if row["city"] and h.event_format != EventFormat.ONLINE else None
    e = estimate(h, place, settings)
    if e is None:
        return None
    return {"mode": e.mode, "transport": round(e.transport), "nights": e.nights,
            "hotel": round(e.hotel), "total": round(e.total), "hours": round(e.hours, 1),
            "train_alternative": None if e.train_alternative is None else round(e.train_alternative)}


def build(conn: sqlite3.Connection, settings: Settings, today: date | None = None) -> dict:
    today = today or date.today()
    events = []
    rows = visible_rows(conn, today)
    i = 0
    while i < len(rows):
        row = rows[i]
        i += 1
        item = {k: row[k] for k in FIELDS}
        item["sources"] = json.loads(row["sources"])
        item["cost_from_campus"] = cost_of(conn, row, settings)
        events.append(item)
    last = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    hidden = conn.execute(
        "SELECT COUNT(*) FROM hackathons WHERE COALESCE(end_date, start_date) >= ?",
        (today.isoformat(),),
    ).fetchone()[0] - len(events)
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "campus": settings.campus_name,
        "cost_note": "Estimation par personne, hors repas et inscription ; pas un prix de billet.",
        "last_run": None if last is None else {
            "started_at": last["started_at"], "finished_at": last["finished_at"],
            "status": last["status"],
        },
        "hidden_count": hidden,
        "events": events,
    }


def write(conn: sqlite3.Connection, settings: Settings) -> Path:
    path = export_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(build(conn, settings), ensure_ascii=False, indent=1))
    tmp.replace(path)                     # la page ne lit jamais un fichier à moitié écrit
    return path


def main() -> int:
    settings = load_settings()
    conn = connect(settings.db_path)
    path = write(conn, settings)
    print(f"{len(json.loads(path.read_text())['events'])} événements exportés dans {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
