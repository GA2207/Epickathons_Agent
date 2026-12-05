"""Stockage SQLite avec fusion automatique des doublons."""

import hashlib
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

from .models import EventFormat, Hackathon, normalize_name

SCHEMA = """
CREATE TABLE IF NOT EXISTS hackathons (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key             TEXT NOT NULL UNIQUE,
    name                  TEXT NOT NULL,
    url                   TEXT NOT NULL,
    start_date            TEXT,
    end_date              TEXT,
    registration_deadline TEXT,
    city                  TEXT,
    country               TEXT,
    event_format          TEXT NOT NULL DEFAULT 'unknown',
    open_to_students      INTEGER,
    registration_fee      REAL,
    theme                 TEXT,
    description           TEXT,
    sources               TEXT NOT NULL DEFAULT '[]',
    first_seen            TEXT NOT NULL,
    last_seen             TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS aliases (
    dedup_key    TEXT PRIMARY KEY,
    hackathon_id INTEGER NOT NULL REFERENCES hackathons(id)
);
CREATE TABLE IF NOT EXISTS pages (
    url          TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL,
    analysed_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL,          -- running | ok | warning | failed
    summary     TEXT
);
CREATE INDEX IF NOT EXISTS idx_hackathons_start ON hackathons(start_date);
"""

# Colonnes complétées par une nouvelle source seulement si elles sont encore vides.
_FILLABLE = [
    "start_date", "end_date", "registration_deadline", "city", "country",
    "open_to_students", "registration_fee", "theme", "description",
]


# Colonnes ajoutées après coup : créées dans les bases existantes sans rien effacer.
_NEW_COLUMNS = {
    "verification": "TEXT NOT NULL DEFAULT 'to_check'",     # to_check | verified
    "official_url": "TEXT",
    "eligibility": "TEXT NOT NULL DEFAULT 'unknown'",
    "eligibility_quote": "TEXT",
    "reserved_for": "TEXT",
    "hidden_reason": "TEXT",            # masquée (à la main ou par règle) : la fiche reste en base
    "verify_attempts": "INTEGER NOT NULL DEFAULT 0",
    "last_verify_attempt": "TEXT",
}


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    existing = [row["name"] for row in conn.execute("PRAGMA table_info(hackathons)")]
    names = list(_NEW_COLUMNS)
    i = 0
    while i < len(names):
        if names[i] not in existing:
            conn.execute(f"ALTER TABLE hackathons ADD COLUMN {names[i]} {_NEW_COLUMNS[names[i]]}")
        i += 1


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _add_missing_columns(conn)
    return conn


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _find_by_url(conn: sqlite3.Connection, h: Hackathon) -> sqlite3.Row | None:
    """Même lien, dates qui se chevauchent, ville compatible et au moins un mot du nom commun.

    Une page peut lister plusieurs villes : des villes différentes ne sont jamais fusionnées ici.
    """
    if h.start_date is None:
        return None
    start, end = _iso(h.start_date), _iso(h.end_date or h.start_date)
    rows = conn.execute(
        """SELECT * FROM hackathons WHERE url = ? AND start_date <= ?
           AND COALESCE(end_date, start_date) >= ?""",
        (h.url, end, start),
    ).fetchall()
    words = {w for w in normalize_name(h.name).split() if len(w) >= 3}
    city = normalize_name(h.city or "")
    matches: list[sqlite3.Row] = []
    i = 0
    while i < len(rows):
        other = normalize_name(rows[i]["city"] or "")
        same_city = not city or not other or city == other
        if same_city and words & set(normalize_name(rows[i]["name"]).split()):
            matches.append(rows[i])
        i += 1
    return matches[0] if len(matches) == 1 else None      # ambigu = pas de fusion


def _find_duplicate(conn: sqlite3.Connection, h: Hackathon) -> sqlite3.Row | None:
    """Même nom et même date, avec la même ville ou une ville inconnue d'un côté."""
    row = conn.execute(
        "SELECT * FROM hackathons WHERE dedup_key = ?", (h.dedup_key,)
    ).fetchone()
    if row is not None:
        return row
    row = conn.execute(
        """SELECT hackathons.* FROM aliases JOIN hackathons ON hackathons.id = hackathon_id
           WHERE aliases.dedup_key = ?""",
        (h.dedup_key,),
    ).fetchone()
    if row is not None:
        return row
    row = _find_by_url(conn, h)
    if row is not None:
        return row
    if h.city:
        return conn.execute(
            "SELECT * FROM hackathons WHERE dedup_key = ?", (h.event_key,)
        ).fetchone()
    rows = conn.execute(
        "SELECT * FROM hackathons WHERE substr(dedup_key, 1, ?) = ?",
        (len(h.event_key), h.event_key),
    ).fetchall()
    # Plusieurs villes possibles : impossible de savoir laquelle, on ne fusionne pas.
    return rows[0] if len(rows) == 1 else None


def upsert(conn: sqlite3.Connection, h: Hackathon) -> bool:
    """Insère l'événement ou le fusionne avec l'existant. Renvoie True si c'est un nouveau."""
    now = datetime.now().isoformat(timespec="seconds")
    row = _find_duplicate(conn, h)
    values = {
        "start_date": _iso(h.start_date),
        "end_date": _iso(h.end_date),
        "registration_deadline": _iso(h.registration_deadline),
        "city": h.city,
        "country": h.country,
        "open_to_students": None if h.open_to_students is None else int(h.open_to_students),
        "registration_fee": h.registration_fee,
        "theme": h.theme,
        "description": h.description,
    }

    if row is None:
        conn.execute(
            """INSERT INTO hackathons (dedup_key, name, url, event_format, sources,
                   first_seen, last_seen, start_date, end_date, registration_deadline,
                   city, country, open_to_students, registration_fee, theme, description)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (h.dedup_key, h.name, h.url, h.event_format.value, json.dumps(h.sources),
             now, now, values["start_date"], values["end_date"],
             values["registration_deadline"], values["city"], values["country"],
             values["open_to_students"], values["registration_fee"], values["theme"],
             values["description"]),
        )
        conn.commit()
        return True

    # Fusion : on garde ce qui est déjà connu, on complète les trous.
    sources = json.loads(row["sources"])
    i = 0
    while i < len(h.sources):
        if h.sources[i] not in sources:
            sources.append(h.sources[i])
        i += 1

    updates = {"sources": json.dumps(sources), "last_seen": now}
    i = 0
    while i < len(_FILLABLE):
        col = _FILLABLE[i]
        if row[col] is None and values[col] is not None:
            updates[col] = values[col]
        i += 1
    if "city" in updates:
        updates["dedup_key"] = h.dedup_key
    if row["event_format"] == EventFormat.UNKNOWN.value and h.event_format != EventFormat.UNKNOWN:
        updates["event_format"] = h.event_format.value

    assignments = ", ".join(f"{col} = ?" for col in updates)
    conn.execute(
        f"UPDATE hackathons SET {assignments} WHERE id = ?",
        (*updates.values(), row["id"]),
    )
    conn.commit()
    return False


def merge_rows(conn: sqlite3.Connection, keep_id: int, duplicate_ids: list[int]) -> None:
    """Complète la fiche conservée avec ses doublons, puis les supprime."""
    with conn:                                  # tout ou rien
        i = 0
        while i < len(duplicate_ids):
            kept = conn.execute("SELECT * FROM hackathons WHERE id = ?", (keep_id,)).fetchone()
            dup = conn.execute(
                "SELECT * FROM hackathons WHERE id = ?", (duplicate_ids[i],)
            ).fetchone()
            sources = list(dict.fromkeys(json.loads(kept["sources"]) + json.loads(dup["sources"])))
            updates = {"sources": json.dumps(sources)}
            j = 0
            while j < len(_FILLABLE):
                col = _FILLABLE[j]
                if kept[col] is None and dup[col] is not None:
                    updates[col] = dup[col]
                j += 1
            if kept["event_format"] == EventFormat.UNKNOWN.value:
                updates["event_format"] = dup["event_format"]
            assignments = ", ".join(f"{col} = ?" for col in updates)
            conn.execute(
                f"UPDATE hackathons SET {assignments} WHERE id = ?", (*updates.values(), keep_id)
            )
            conn.execute(
                "UPDATE aliases SET hackathon_id = ? WHERE hackathon_id = ?", (keep_id, dup["id"])
            )
            conn.execute(
                "INSERT OR REPLACE INTO aliases VALUES (?, ?)", (dup["dedup_key"], keep_id)
            )
            conn.execute("DELETE FROM hackathons WHERE id = ?", (dup["id"],))
            i += 1


def save_verification(conn: sqlite3.Connection, row_id: int, update: dict, key: str) -> None:
    """Enregistre les informations prouvées. La clé d'origine reste, la nouvelle devient un alias."""
    assignments = ", ".join(f"{col} = ?" for col in update)
    with conn:
        conn.execute(f"UPDATE hackathons SET {assignments} WHERE id = ?", (*update.values(), row_id))
        conn.execute("INSERT OR IGNORE INTO aliases VALUES (?, ?)", (key, row_id))


def page_hash(page) -> str:
    return hashlib.sha256(page.text.encode()).hexdigest()


def is_unchanged(conn: sqlite3.Connection, url: str, content_hash: str) -> bool:
    row = conn.execute("SELECT content_hash FROM pages WHERE url = ?", (url,)).fetchone()
    return row is not None and row["content_hash"] == content_hash


def remember_page(conn: sqlite3.Connection, url: str, content_hash: str) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO pages VALUES (?, ?, ?)",
                     (url, content_hash, datetime.now().isoformat(timespec="seconds")))


def _row_to_hackathon(row: sqlite3.Row) -> Hackathon:
    students = row["open_to_students"]
    return Hackathon(
        name=row["name"],
        url=row["url"],
        source="db",
        start_date=_parse_date(row["start_date"]),
        end_date=_parse_date(row["end_date"]),
        registration_deadline=_parse_date(row["registration_deadline"]),
        city=row["city"],
        country=row["country"],
        event_format=EventFormat(row["event_format"]),
        open_to_students=None if students is None else bool(students),
        registration_fee=row["registration_fee"],
        theme=row["theme"],
        description=row["description"],
        sources=json.loads(row["sources"]),
    )


# Fiches affichées : à venir, pas masquées à la main, pas réservées à une autre école.
VISIBLE_SQL = """(start_date IS NULL OR COALESCE(end_date, start_date) >= ?)
    AND hidden_reason IS NULL
    AND (eligibility != 'school_only' OR COALESCE(reserved_for, '') LIKE '%epitech%')"""


def list_upcoming(conn: sqlite3.Connection, today: date | None = None,
                  include_hidden: bool = False) -> list[Hackathon]:
    """Événements à venir (ou sans date connue), triés par date de début.

    Ceux réservés à une autre école ou masqués à la main restent en base, sans être affichés.
    """
    today = today or date.today()
    rows = conn.execute(
        """SELECT * FROM hackathons
           WHERE (start_date IS NULL OR COALESCE(end_date, start_date) >= ?)
             AND (? OR (hidden_reason IS NULL AND (eligibility != 'school_only'
                  OR COALESCE(reserved_for, '') LIKE '%epitech%')))
           ORDER BY start_date IS NULL, start_date""",
        (today.isoformat(), include_hidden),
    ).fetchall()
    result: list[Hackathon] = []
    i = 0
    while i < len(rows):
        result.append(_row_to_hackathon(rows[i]))
        i += 1
    return result
