from datetime import date

from hackathon_finder import verify
from hackathon_finder.db import connect, list_upcoming, save_verification, upsert
from hackathon_finder.models import Hackathon
from hackathon_finder.verify import Eligibility

TODAY = date(2026, 12, 2)
TEXT = "Rendez-vous du 19 au 21 mars 2027 à Strasbourg. Réservé aux élèves de CentraleSupélec."


def _check(**changes):
    values = {
        "same_event": True, "is_official": True, "start_date": "2027-03-19", "end_date": "2027-03-21",
        "registration_deadline": None, "city": "Strasbourg", "registration_fee_eur": 40,
        "date_quote": "du 19 au 21 mars 2027", "eligibility": Eligibility.SCHOOL_ONLY,
        "eligibility_quote": "Réservé aux élèves de CentraleSupélec",
        "reserved_for": "CentraleSupélec", "useful_links": [],
    }
    return verify.Check(**{**values, **changes})


def _row(tmp_path):
    conn = connect(tmp_path / "test.db")
    upsert(conn, Hackathon(name="Hacking Health Camp", url="https://h.fr", source="s",
                           start_date=date(2027, 3, 20), end_date=date(2027, 3, 22), city="Strasbourg"))
    return conn, conn.execute("SELECT * FROM hackathons").fetchone()


def test_dates_need_a_real_quote(tmp_path):
    _, row = _row(tmp_path)
    assert verify.dates_are_proven(_check(), TEXT, row, TODAY)
    assert not verify.dates_are_proven(_check(date_quote="le 19 mars, c'est promis"), TEXT, row, TODAY)
    assert not verify.dates_are_proven(_check(start_date="2027-03-18"), TEXT, row, TODAY)
    assert not verify.dates_are_proven(_check(start_date="2026-03-19", end_date="2026-03-21"), TEXT, row, TODAY)
    assert not verify.dates_are_proven(_check(date_quote=None), TEXT, row, TODAY)


def test_eligibility_without_proof_is_unknown():
    assert verify.proven_eligibility(_check(), TEXT)[0] == Eligibility.SCHOOL_ONLY
    assert verify.proven_eligibility(_check(eligibility_quote="Réservé à HEC"), TEXT)[0] == Eligibility.UNKNOWN
    assert verify.proven_eligibility(_check(eligibility_quote=None), TEXT)[0] == Eligibility.UNKNOWN


def _save(conn, row, check):
    update = verify.to_update(row, {"check": check, "verified": True, "url": "https://h.fr",
                                    "eligibility": check.eligibility, "quote": check.eligibility_quote})
    save_verification(conn, row["id"], update, verify.new_key(row, update))


def test_other_school_is_hidden_but_kept(tmp_path):
    conn, row = _row(tmp_path)
    _save(conn, row, _check())
    assert list_upcoming(conn, TODAY) == []
    kept = list_upcoming(conn, TODAY, include_hidden=True)
    assert kept[0].start_date == date(2027, 3, 19)      # date officielle


def test_epitech_only_stays_visible(tmp_path):
    conn, row = _row(tmp_path)
    _save(conn, row, _check(reserved_for="Epitech"))
    assert len(list_upcoming(conn, TODAY)) == 1


def test_corrected_event_is_not_recreated(tmp_path):
    conn, row = _row(tmp_path)
    _save(conn, row, _check(eligibility=Eligibility.EVERYONE))
    wrong = Hackathon(name="Hacking Health Camp", url="https://x.fr", source="s", start_date=date(2027, 3, 20), city="Strasbourg")
    right = Hackathon(name="Hacking Health Camp", url="https://y.fr", source="s", start_date=date(2027, 3, 19), city="Strasbourg")
    assert not upsert(conn, wrong)
    assert not upsert(conn, right)
    assert list_upcoming(conn, TODAY)[0].start_date == date(2027, 3, 19)


def test_aggregators_are_not_proof():
    assert verify.host_in("https://www.hackathonhub.eu/x", verify.AGGREGATORS)
    assert not verify.host_in("https://hackathon.laval-virtual.com/", verify.AGGREGATORS)


def test_manually_hidden_event_stays_hidden_after_next_collection(tmp_path):
    conn, row = _row(tmp_path)
    with conn:
        conn.execute("UPDATE hackathons SET hidden_reason = 'hors sujet'")
    again = Hackathon(name="Hacking Health Camp", url="https://z.fr", source="s",
                      start_date=date(2027, 3, 20), city="Strasbourg")
    assert not upsert(conn, again)
    assert list_upcoming(conn, TODAY) == []
    assert len(list_upcoming(conn, TODAY, include_hidden=True)) == 1
