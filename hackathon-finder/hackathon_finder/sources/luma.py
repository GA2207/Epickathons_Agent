"""Luma : très utilisé par la scène tech/IA parisienne.

Pas de recherche publique par mot-clé : on parcourt tous les événements de la
page « Paris » (seule ville française suivie par Luma) et on filtre les hackathons.
"""

import json
import re
from datetime import date, datetime

from ..france import looks_like_hackathon
from ..models import EventFormat, Hackathon
from .base import PoliteClient, Source

PLACE_PAGE = "https://luma.com/{slug}"
EVENTS_API = "https://api.lu.ma/discover/get-paginated-events"
PLACES = ["paris"]
MAX_PAGES = 20

_FORMATS = {"offline": EventFormat.ONSITE, "online": EventFormat.ONLINE}


def extract_place_id(html: str) -> str | None:
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S)
    if not m:
        return None
    data = json.loads(m.group(1))["props"]["pageProps"].get("initialData", {}).get("data", {})
    return (data.get("place") or {}).get("api_id")


def _to_date(value: str | None) -> date | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).date()


def parse_entry(entry: dict) -> Hackathon | None:
    event = entry.get("event", {})
    if not looks_like_hackathon(event.get("name")):
        return None
    geo = event.get("geo_address_info") or {}
    if geo.get("country_code") not in (None, "FR"):
        return None
    return Hackathon(
        name=event["name"].strip(),
        url=f"https://luma.com/{event['url']}",
        source="luma",
        start_date=_to_date(event.get("start_at")),
        end_date=_to_date(event.get("end_at")),
        city=geo.get("city"),
        event_format=_FORMATS.get(event.get("location_type"), EventFormat.UNKNOWN),
        registration_fee=0.0 if (entry.get("ticket_info") or {}).get("is_free") else None,
    )


class LumaSource(Source):
    name = "luma"

    def fetch(self, client: PoliteClient) -> list[Hackathon]:
        results: list[Hackathon] = []
        p = 0
        while p < len(PLACES):
            place_id = extract_place_id(client.get(PLACE_PAGE.format(slug=PLACES[p])).text)
            if place_id is None:
                raise RuntimeError(f"Luma : identifiant introuvable pour {PLACES[p]}")
            cursor = None
            page = 0
            while page < MAX_PAGES:
                params = {"discover_place_api_id": place_id, "pagination_limit": 50}
                if cursor:
                    params["pagination_cursor"] = cursor
                data = client.get(EVENTS_API, params=params).json()
                entries = data.get("entries", [])
                i = 0
                while i < len(entries):
                    parsed = parse_entry(entries[i])
                    if parsed is not None:
                        results.append(parsed)
                    i += 1
                cursor = data.get("next_cursor")
                if not data.get("has_more") or not cursor:
                    break
                page += 1
            p += 1
        return results
