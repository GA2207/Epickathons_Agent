"""MLH : les événements sont dans un JSON embarqué dans la page (Inertia.js)."""

import json
import re
from datetime import date, datetime

from ..models import EventFormat, Hackathon
from .base import PoliteClient, Source

SEASON_URL = "https://www.mlh.com/seasons/{season}/events"

_FORMATS = {
    "physical": EventFormat.ONSITE,
    "digital": EventFormat.ONLINE,
    "hybrid": EventFormat.HYBRID,
}


def current_season(today: date | None = None) -> int:
    """La saison MLH « 2027 » va d'août 2026 à juillet 2027."""
    today = today or date.today()
    return today.year + 1 if today.month >= 8 else today.year


def extract_events(html: str) -> list[dict]:
    m = re.search(
        r'<script data-page="app" type="application/json">(.*?)</script>', html, re.S
    )
    if not m:
        return []
    return json.loads(m.group(1))["props"].get("upcomingEvents", [])


def _to_date(value: str | None) -> date | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).date()


def parse_item(item: dict) -> Hackathon | None:
    address = item.get("venueAddress") or {}
    if address.get("country") != "FR":
        return None
    focus = (item.get("customFields") or {}).get("hackathon_focus") or []
    return Hackathon(
        name=item["name"].strip(),
        url=item.get("websiteUrl") or f"https://www.mlh.com{item['url']}",
        source="mlh",
        start_date=_to_date(item.get("startsAt")),
        end_date=_to_date(item.get("endsAt")),
        city=address.get("city"),
        event_format=_FORMATS.get(item.get("formatType"), EventFormat.UNKNOWN),
        open_to_students=True,          # MLH = ligue de hackathons étudiants
        theme=", ".join(focus) or None,
    )


class MlhSource(Source):
    name = "mlh"

    def fetch(self, client: PoliteClient) -> list[Hackathon]:
        url = SEASON_URL.format(season=current_season())
        html = client.get(url, params={"region": "EMEA"}).text
        events = extract_events(html)
        results: list[Hackathon] = []
        i = 0
        while i < len(events):
            parsed = parse_item(events[i])
            if parsed is not None:
                results.append(parsed)
            i += 1
        return results
