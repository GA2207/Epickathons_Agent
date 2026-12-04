"""Eventbrite : page de recherche « hackathon » en France, lue via son JSON-LD (schema.org).

La recherche Eventbrite est très bruitée (soirées networking, recrutement…) :
on ne garde que ce qui contient vraiment un mot de type « hackathon ».
"""

import json
import re
from datetime import date

from ..france import looks_like_hackathon
from ..models import EventFormat, Hackathon
from .base import PoliteClient, Source

SEARCH_URL = "https://www.eventbrite.fr/d/france/{query}/"
QUERIES = ["hackathon", "game-jam", "datathon"]
MAX_PAGES = 5

_MODES = {
    "https://schema.org/OfflineEventAttendanceMode": EventFormat.ONSITE,
    "https://schema.org/OnlineEventAttendanceMode": EventFormat.ONLINE,
    "https://schema.org/MixedEventAttendanceMode": EventFormat.HYBRID,
}


def extract_events(html: str) -> list[dict]:
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    events: list[dict] = []
    i = 0
    while i < len(blocks):
        data = json.loads(blocks[i])
        if isinstance(data, dict) and data.get("@type") == "ItemList":
            items = data.get("itemListElement", [])
            j = 0
            while j < len(items):
                events.append(items[j].get("item", {}))
                j += 1
        i += 1
    return events


def _to_date(value: str | None) -> date | None:
    return date.fromisoformat(value[:10]) if value else None


def parse_item(item: dict) -> Hackathon | None:
    if not looks_like_hackathon(item.get("name"), item.get("description")):
        return None
    location = item.get("location")
    address: dict = {}
    if isinstance(location, dict) and isinstance(location.get("address"), dict):
        address = location["address"]
    country = address.get("addressCountry")
    if country and country != "FR":
        return None
    return Hackathon(
        name=item["name"].strip(),
        url=item["url"],
        source="eventbrite",
        start_date=_to_date(item.get("startDate")),
        end_date=_to_date(item.get("endDate")),
        city=address.get("addressLocality"),
        event_format=_MODES.get(item.get("eventAttendanceMode"), EventFormat.UNKNOWN),
        description=item.get("description"),
    )


class EventbriteSource(Source):
    name = "eventbrite"

    def fetch(self, client: PoliteClient) -> list[Hackathon]:
        results: list[Hackathon] = []
        seen_urls: set[str] = set()
        q = 0
        while q < len(QUERIES):
            page = 1
            while page <= MAX_PAGES:
                html = client.get(SEARCH_URL.format(query=QUERIES[q]), params={"page": page}).text
                events = extract_events(html)
                new_on_page = 0
                i = 0
                while i < len(events):
                    url = events[i].get("url")
                    if url and url not in seen_urls:
                        seen_urls.add(url)
                        new_on_page += 1
                        parsed = parse_item(events[i])
                        if parsed is not None:
                            results.append(parsed)
                    i += 1
                if new_on_page == 0:
                    break
                page += 1
            q += 1
        return results
