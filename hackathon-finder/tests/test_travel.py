from datetime import date

from hackathon_finder import travel
from hackathon_finder.config import load_settings
from hackathon_finder.models import EventFormat, Hackathon
from hackathon_finder.travel import Place

S = load_settings()
PARIS = Place(48.857, 2.347, 2_100_000)
LYON = Place(45.760, 4.860, 520_000)
SOPHIA = Place(43.627, 7.029, 12_000)


def _h(city, days=2, fmt=EventFormat.ONSITE):
    return Hackathon(name="X", url="u", source="s", start_date=date(2027, 3, 1),
                     end_date=date(2027, 3, days), city=city, event_format=fmt)


def test_long_trip_uses_plane_and_shows_train():
    e = travel.estimate(_h("Paris"), PARIS, S)
    assert e.mode == "plane"
    assert e.train_alternative == 180
    assert e.nights == 2                              # la veille + une nuit d'événement
    assert e.total == e.transport + 2 * S.hotel_paris


def test_medium_trip_uses_train():
    e = travel.estimate(_h("Lyon"), LYON, S)
    assert e.mode == "train" and e.train_alternative is None
    assert e.hotel == 2 * S.hotel_big_city


def test_local_trip_has_no_hotel():
    e = travel.estimate(_h("Sophia Antipolis", 3), SOPHIA, S)
    assert e.mode == "local" and e.nights == 0 and e.total == 18


def test_online_is_free_and_unknown_is_not_invented():
    assert travel.estimate(_h(None, fmt=EventFormat.ONLINE), None, S).total == 0
    assert travel.estimate(_h(None), None, S) is None
    assert travel.estimate(_h("Ville inconnue"), None, S) is None


def test_first_city():
    assert travel.first_city("Paris, Guyancourt, Créteil") == "Paris"
    assert travel.first_city("Changé (Laval)") == "Changé"


def test_geocode_reads_cache_and_alias(tmp_path):
    from hackathon_finder.db import connect
    conn = connect(tmp_path / "t.db")
    conn.execute(travel.CACHE_SCHEMA)
    conn.execute("INSERT INTO places VALUES ('Valbonne', 43.6, 7.0, 12000)")
    assert travel.geocode(conn, "Sophia Antipolis").lat == 43.6
