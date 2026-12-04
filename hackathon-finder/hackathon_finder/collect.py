"""Lance toutes les sources et enregistre les résultats.

Usage : .venv/bin/python -m hackathon_finder.collect [--only devpost,luma]
"""

import argparse
import sys

from .config import load_settings
from .db import connect, upsert
from .sources import ALL_SOURCES, PoliteClient


def run(wanted: set[str] | None = None) -> dict:
    settings = load_settings()
    conn = connect(settings.db_path)
    client = PoliteClient(settings)
    failures: list[str] = []
    new = 0
    i = 0
    while i < len(ALL_SOURCES):
        source = ALL_SOURCES[i]
        i += 1
        if wanted is not None and source.name not in wanted:
            continue
        # Une source en panne ne doit pas bloquer les autres.
        try:
            found = source.fetch(client)
        except Exception as exc:
            failures.append(source.name)
            print(f"[{source.name}] ERREUR : {exc}", file=sys.stderr)
            continue
        added = 0
        j = 0
        while j < len(found):
            if upsert(conn, found[j]):
                added += 1
            j += 1
        new += added
        print(f"[{source.name}] {len(found)} trouvé(s), {added} nouveau(x)")
        j = 0
        while j < len(found):
            h = found[j]
            print(f"    {h.start_date or '????-??-??'}  {h.city or '?':<15}  {h.name}")
            j += 1
    client.close()
    conn.close()
    return {"new": new, "failures": failures}


def main() -> int:
    parser = argparse.ArgumentParser(description="Collecte des hackathons en France")
    parser.add_argument("--only", help="sources à lancer, séparées par des virgules")
    args = parser.parse_args()
    result = run(set(args.only.split(",")) if args.only else None)
    return 1 if result["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
