from datetime import date

from hackathon_finder.db import connect, list_upcoming, upsert
from hackathon_finder.models import EventFormat, Hackathon, normalize_name


def test_normalize_name_ignores_year_accents_and_noise():
    assert normalize_name("Hackathon Éco-Énergie – Nice 2027 !") == "eco energie nice"
    assert normalize_name("Eco Energie Nice") == "eco energie nice"


def test_same_event_from_two_sources_is_merged(tmp_path):
    conn = connect(tmp_path / "test.db")
    a = Hackathon(
        name="Hackathon IA Nice 2027",
        url="https://devpost.com/ia-nice",
        source="devpost",
        start_date=date(2027, 3, 12),
    )
    b = Hackathon(
        name="IA Nice",
        url="https://hackathon.com/ia-nice",
        source="hackathon.com",
        start_date=date(2027, 3, 12),
        city="Nice",
        event_format=EventFormat.ONSITE,
    )
    assert upsert(conn, a) is True
    assert upsert(conn, b) is False

    events = list_upcoming(conn, today=date(2027, 1, 1))
    assert len(events) == 1
    merged = events[0]
    assert merged.city == "Nice"
    assert merged.event_format == EventFormat.ONSITE
    assert merged.sources == ["https://devpost.com/ia-nice", "https://hackathon.com/ia-nice"]


def test_past_events_are_hidden(tmp_path):
    conn = connect(tmp_path / "test.db")
    upsert(conn, Hackathon(name="Old", url="u1", source="s", start_date=date(2026, 1, 1)))
    upsert(conn, Hackathon(name="Next", url="u2", source="s", start_date=date(2027, 6, 1)))
    upsert(conn, Hackathon(name="Undated", url="u3", source="s"))

    names = [h.name for h in list_upcoming(conn, today=date(2026, 12, 1))]
    assert names == ["Next", "Undated"]


def test_same_name_and_date_in_two_cities_are_two_events(tmp_path):
    conn = connect(tmp_path / "test.db")
    day = date(2027, 1, 9)
    assert upsert(conn, Hackathon(name="CS Network", url="u1", source="s", start_date=day, city="Metz"))
    assert upsert(conn, Hackathon(name="CS Network", url="u2", source="s", start_date=day, city="Rennes"))
    # Sans ville, on ne peut pas choisir entre Metz et Rennes : événement séparé.
    assert upsert(conn, Hackathon(name="CS Network", url="u3", source="s", start_date=day))
    # Le même événement revu est bien fusionné.
    assert not upsert(conn, Hackathon(name="CS Network", url="u4", source="s", start_date=day, city="metz"))
