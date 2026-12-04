from datetime import date

from hackathon_finder import dedup
from hackathon_finder.db import connect, merge_rows, upsert
from hackathon_finder.models import EventFormat, Hackathon

TODAY = date(2026, 12, 2)


def _add(conn, name, start, city=None, fmt=EventFormat.ONSITE):
    h = Hackathon(name=name, url=f"https://s.fr/{name}", source="s", start_date=start, city=city,
                  event_format=fmt)
    upsert(conn, h)
    return h


def test_merge_is_remembered_by_next_collection(tmp_path):
    conn = connect(tmp_path / "test.db")
    _add(conn, "Builders Lab", date(2027, 7, 3))
    dup = _add(conn, "Builders Lab RAISE Summit", date(2027, 7, 3), "Paris")
    merge_rows(conn, 1, [2])
    rows = dedup.load_rows(conn, TODAY)
    assert len(rows) == 1
    assert rows[0]["city"] == "Paris"
    assert "RAISE" in rows[0]["sources"]
    assert upsert(conn, dup) is False            # ne réapparaît pas
    assert len(dedup.load_rows(conn, TODAY)) == 1


def test_validate_rejects_bad_groups(tmp_path):
    conn = connect(tmp_path / "test.db")
    _add(conn, "A", date(2027, 1, 1))
    _add(conn, "B", date(2027, 2, 1))
    _add(conn, "C", date(2027, 1, 1), fmt=EventFormat.ONLINE)
    _add(conn, "D", date(2027, 1, 1))
    rows = dedup.load_rows(conn, TODAY)

    def check(ids):
        return dedup.validate([dedup.DuplicateGroup(ids=ids, reason="")], rows)

    assert check([1, 2]) == []       # dates différentes
    assert check([1, 3]) == []       # présentiel / en ligne
    assert check([1, 99]) == []      # identifiant inventé
    assert check([1, 1]) == []
    assert len(check([1, 4])) == 1


def test_same_url_renamed_event_is_merged_but_not_other_city(tmp_path):
    conn = connect(tmp_path / "test.db")

    def add(name, city):
        return upsert(conn, Hackathon(name=name, url="https://s.fr/e", source="s", city=city,
                                      start_date=date(2027, 7, 3)))

    assert add("Builders Lab 2027", "Paris") is True
    assert add("RAISE Builders Lab", "Paris") is False
    assert add("Builders Lab Lyon", "Lyon") is True        # même page, autre ville
    assert add("Salon du climat", "Paris") is True         # même page, autre événement
