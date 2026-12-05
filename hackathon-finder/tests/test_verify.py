from datetime import date

from hackathon_finder import verify
from hackathon_finder.db import connect, list_upcoming, save_verification, upsert
from hackathon_finder.models import EventFormat, Hackathon
from hackathon_finder.verify import Eligibility

TODAY = date(2026, 12, 2)
TEXT = "Rendez-vous du 19 au 21 mars 2027 à Strasbourg. Réservé aux élèves de CentraleSupélec."


def _check(**changes):
    values = {
        "same_event": True, "is_official": True, "start_date": "2027-03-19", "end_date": "2027-03-21",
        "registration_deadline": None, "city": "Strasbourg", "registration_fee_eur": 40,
        "date_quote": "du 19 au 21 mars 2027", "eligibility": Eligibility.SCHOOL_ONLY,
        "eligibility_quote": "Réservé aux élèves de CentraleSupélec",
        "reserved_for": "CentraleSupélec", "organizer": "Hacking Health", "organizer_country": "FR",
        "organizer_quote": "à Strasbourg", "useful_links": [],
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
                                    "eligibility": check.eligibility, "quote": check.eligibility_quote,
                                    "organizer_in_france": True})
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


def _online_row(tmp_path, hidden=None):
    conn = connect(tmp_path / "o.db")
    upsert(conn, Hackathon(name="Jam", url="https://j.fr", source="s", start_date=date(2027, 2, 1),
                           event_format=EventFormat.ONLINE))
    if hidden:
        with conn:
            conn.execute("UPDATE hackathons SET hidden_reason = ?", (hidden,))
    return conn.execute("SELECT * FROM hackathons").fetchone()


def test_organizer_in_france_needs_country_and_real_quote():
    assert verify.organizer_in_france(_check(), TEXT)
    assert not verify.organizer_in_france(_check(organizer_country="US"), TEXT)
    assert not verify.organizer_in_france(_check(organizer_quote="à Lyon, promis"), TEXT)
    assert not verify.organizer_in_france(_check(organizer_quote=None), TEXT)


def test_online_event_hidden_unless_french_organizer_is_proven(tmp_path):
    row = _online_row(tmp_path)
    assert verify.online_visibility(row, None) == {"hidden_reason": verify.ONLINE_HIDDEN}
    assert verify.online_visibility(row, {"organizer_in_france": False}) == {"hidden_reason": verify.ONLINE_HIDDEN}
    assert verify.online_visibility(row, {"organizer_in_france": True}) == {}


def test_automatic_hide_can_be_lifted_but_manual_never(tmp_path):
    auto = _online_row(tmp_path, verify.ONLINE_HIDDEN)
    assert verify.online_visibility(auto, {"organizer_in_france": True}) == {"hidden_reason": None}
    conn = connect(tmp_path / "m.db")
    upsert(conn, Hackathon(name="Jam", url="https://j.fr", source="s", start_date=date(2027, 2, 1),
                           event_format=EventFormat.ONLINE))
    with conn:
        conn.execute("UPDATE hackathons SET hidden_reason = 'hors sujet'")
    manual = conn.execute("SELECT * FROM hackathons").fetchone()
    assert verify.online_visibility(manual, {"organizer_in_france": True}) == {}


def test_onsite_events_are_not_concerned(tmp_path):
    _, row = _row(tmp_path)
    assert verify.online_visibility(row, None) == {}


def test_failed_checks_are_spaced_out(tmp_path):
    conn, row = _row(tmp_path)
    assert verify.due_for_check(row, TODAY)
    for attempts, last, due in ((1, "2026-12-01", True), (2, "2026-12-01", False),
                                (2, "2026-11-05", False), (2, "2026-11-04", True), (5, "2026-11-01", True)):
        with conn:
            conn.execute("UPDATE hackathons SET verify_attempts = ?, last_verify_attempt = ?", (attempts, last))
        row = conn.execute("SELECT * FROM hackathons").fetchone()
        assert verify.due_for_check(row, TODAY) is due, (attempts, last)
    assert verify.attempt_update(row, False, TODAY)["verify_attempts"] == 6
    assert verify.attempt_update(row, True, TODAY)["verify_attempts"] == 0
