"""Tests des parseurs sur des extraits réels (copiés le 01/12/2026), sans réseau."""

import json
from datetime import date

from hackathon_finder.france import looks_french, looks_like_hackathon
from hackathon_finder.models import EventFormat
from hackathon_finder.sources import devpost, eventbrite, luma, mlh


# --- france.py ---------------------------------------------------------------

def test_looks_french():
    assert looks_french("Station F, Paris")
    assert looks_french("Sophia Antipolis")
    assert looks_french("Saint-Étienne")
    assert not looks_french("Online")
    assert not looks_french("Brighton")
    assert not looks_french("Nicaragua")          # « nice » ne doit pas matcher par accident


def test_looks_like_hackathon():
    assert looks_like_hackathon("Paris AI Hackathon")
    assert looks_like_hackathon("Global Game Jam Nice")
    assert not looks_like_hackathon("HackerX - Lyon (AI) - Employer Ticket")
    assert not looks_like_hackathon("Startup Pitch & Networking Paris")


# --- Devpost -----------------------------------------------------------------

def test_devpost_parse_period():
    assert devpost.parse_period("Dec 05 - 06, 2026") == (date(2026, 12, 5), date(2026, 12, 6))
    assert devpost.parse_period("Nov 29 - Dec 06, 2026") == (date(2026, 11, 29), date(2026, 12, 6))
    assert devpost.parse_period("Nov 03, 2026 - Feb 01, 2027") == (date(2026, 11, 3), date(2027, 2, 1))
    assert devpost.parse_period("Dec 28 - Jan 02, 2027") == (date(2026, 12, 28), date(2027, 1, 2))
    assert devpost.parse_period("n'importe quoi") == (None, None)


def test_devpost_keeps_only_france():
    base = {
        "title": "Hack Lyon",
        "url": "https://hack-lyon.devpost.com/",
        "submission_period_dates": "Mar 03 - 05, 2027",
        "themes": [{"id": 1, "name": "AI"}],
    }
    fr = devpost.parse_item({**base, "displayed_location": {"location": "Lyon, France"}})
    assert fr is not None
    assert fr.start_date == date(2027, 3, 3)
    assert fr.event_format == EventFormat.ONSITE
    assert fr.theme == "AI"
    assert devpost.parse_item({**base, "displayed_location": {"location": "Mumbai"}}) is None


# --- MLH ---------------------------------------------------------------------

def _mlh_event(country: str) -> dict:
    return {
        "name": "HackUDC ",
        "url": "/events/hackudc/prizes",
        "websiteUrl": "https://hackudc.gpul.org",
        "startsAt": "2027-02-26T22:00:00Z",
        "endsAt": "2027-02-28T18:00:00Z",
        "formatType": "physical",
        "customFields": {"hackathon_focus": ["Software"]},
        "venueAddress": {"city": "A Coruña", "country": country},
    }


def test_mlh_extract_and_filter():
    props = {"props": {"upcomingEvents": [_mlh_event("ES"), _mlh_event("FR")]}}
    html = f'<script data-page="app" type="application/json">{json.dumps(props)}</script>'
    events = mlh.extract_events(html)
    assert len(events) == 2
    assert mlh.parse_item(events[0]) is None
    h = mlh.parse_item(events[1])
    assert h is not None and h.name == "HackUDC" and h.open_to_students is True
    assert h.event_format == EventFormat.ONSITE


def test_mlh_season():
    assert mlh.current_season(date(2026, 12, 1)) == 2027
    assert mlh.current_season(date(2027, 3, 1)) == 2027
    assert mlh.current_season(date(2027, 9, 1)) == 2028


# --- Eventbrite --------------------------------------------------------------

def test_eventbrite_filters_noise():
    item_list = {
        "@type": "ItemList",
        "itemListElement": [
            {"item": {"name": "Startup Pitch & Networking Paris", "url": "https://eb/1",
                      "startDate": "2027-01-12"}},
            {"item": {"name": "Hackathon Climat Marseille", "url": "https://eb/2",
                      "startDate": "2027-02-06", "endDate": "2027-02-07",
                      "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
                      "location": {"address": {"addressLocality": "Marseille",
                                               "addressCountry": "FR"}}}},
        ],
    }
    html = f'<script type="application/ld+json">{json.dumps(item_list)}</script>'
    events = eventbrite.extract_events(html)
    parsed = [eventbrite.parse_item(e) for e in events]
    assert parsed[0] is None
    assert parsed[1] is not None
    assert parsed[1].city == "Marseille"
    assert parsed[1].end_date == date(2027, 2, 7)
    assert parsed[1].event_format == EventFormat.ONSITE


# --- Luma --------------------------------------------------------------------

def test_luma_parse_entry():
    entry = {
        "event": {
            "name": "Paris AI Hackathon",
            "url": "abc123",
            "start_at": "2026-12-12T09:00:00.000Z",
            "end_at": "2026-12-13T18:00:00.000Z",
            "location_type": "offline",
            "geo_address_info": {"city": "Paris", "country_code": "FR"},
        },
        "ticket_info": {"is_free": True},
    }
    h = luma.parse_entry(entry)
    assert h is not None
    assert h.url == "https://luma.com/abc123"
    assert h.start_date == date(2026, 12, 12)
    assert h.registration_fee == 0.0

    entry["event"]["name"] = "Therapeutics Built on Ethical Data"
    assert luma.parse_entry(entry) is None


def test_luma_extract_place_id():
    next_data = {"props": {"pageProps": {"initialData": {"data": {"place": {"api_id": "discplace-X"}}}}}}
    html = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(next_data)}</script>'
    assert luma.extract_place_id(html) == "discplace-X"
