"""Devpost : API JSON utilisée par leur propre page de liste.

On ne récupère que les hackathons en présentiel, puis on garde ceux dont
le lieu (texte libre) ressemble à la France.
"""

import re
from datetime import date

from ..france import looks_french
from ..models import EventFormat, Hackathon
from .base import PoliteClient, Source

API_URL = "https://devpost.com/api/hackathons"
MAX_PAGES = 30

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def parse_period(text: str) -> tuple[date | None, date | None]:
    """Formats rencontrés :
    « Dec 05 - 06, 2026 », « Nov 29 - Dec 06, 2026 », « Nov 03, 2026 - Feb 01, 2027 ».
    """
    m = re.match(
        r"(\w{3}) (\d{1,2})(?:, (\d{4}))? - (?:(\w{3}) )?(\d{1,2}), (\d{4})", text.strip()
    )
    if not m:
        return None, None
    m1, d1, y1, m2, d2, y2 = m.groups()
    end_year = int(y2)
    end_month = _MONTHS.get((m2 or m1).lower())
    start_month = _MONTHS.get(m1.lower())
    if start_month is None or end_month is None:
        return None, None
    if y1:
        start_year = int(y1)
    elif start_month > end_month:          # « Dec 28 - Jan 02, 2027 »
        start_year = end_year - 1
    else:
        start_year = end_year
    return date(start_year, start_month, int(d1)), date(end_year, end_month, int(d2))


def parse_item(item: dict) -> Hackathon | None:
    location = item.get("displayed_location", {}).get("location", "")
    if not looks_french(location):
        return None
    start, end = parse_period(item.get("submission_period_dates", ""))
    themes = item.get("themes") or []
    names: list[str] = []
    i = 0
    while i < len(themes):
        names.append(themes[i]["name"])
        i += 1
    event_format = EventFormat.HYBRID if "online" in location.lower() else EventFormat.ONSITE
    return Hackathon(
        name=item["title"],
        url=item["url"],
        source="devpost",
        start_date=start,
        end_date=end,
        city=location,
        event_format=event_format,
        theme=", ".join(names) or None,
    )


class DevpostSource(Source):
    name = "devpost"

    def fetch(self, client: PoliteClient) -> list[Hackathon]:
        results: list[Hackathon] = []
        page = 1
        while page <= MAX_PAGES:
            data = client.get(
                API_URL,
                params={
                    "status[]": ["upcoming", "open"],
                    "challenge_type[]": "in-person",
                    "page": page,
                },
            ).json()
            items = data.get("hackathons", [])
            if not items:
                break
            i = 0
            while i < len(items):
                parsed = parse_item(items[i])
                if parsed is not None:
                    results.append(parsed)
                i += 1
            page += 1
        return results
