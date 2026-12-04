from datetime import datetime

from hackathon_finder import dedup, weekly


def _event(**changes):
    values = {"name": "Hack <Nice>", "start_date": "2027-02-12", "end_date": "2027-02-14",
              "city": "Nice", "event_format": "onsite", "eligibility": "everyone",
              "verification": "verified", "official_url": "https://h.fr/?a=1&b=2", "url": "u",
              "first_seen": "2026-12-07T12:40:00", "cost_from_campus": {"total": 18}}
    return {**values, **changes}


RESULTS = {"agent": {"budget_hit": False, "failures": 0, "cost": 0.4},
           "collect": {"failures": []}, "dedup": {"doubtful": [], "cost": 0.01},
           "verify": {"budget_hit": False, "failures": 0, "cost": 0.1}}


def test_line_is_escaped():
    line = weekly.event_line(_event())
    assert "Hack &lt;Nice&gt;" in line and "a=1&amp;b=2" in line
    assert "12/02-14/02" in line and "~18 €" in line and "✅" in line


def test_summary_lists_only_new_events():
    data = {"events": [_event(), _event(name="Ancien", first_seen="2026-11-01T10:00:00",
                                        verification="to_check")], "hidden_count": 3}
    text = weekly.summary(data, datetime(2026, 12, 7, 12, 30), RESULTS, "ok")
    assert "1 nouveau(x)" in text and "Ancien" not in text
    assert "2 hackathons à venir · 1 à vérifier · 3 masqué(s)" in text
    assert "coût 0.51 $" in text


def test_summary_reports_problems():
    results = {**RESULTS, "collect": {"failures": ["luma"]},
               "dedup": {"doubtful": [["#1 A", "#2 B"]], "cost": 0}}
    text = weekly.summary({"events": [], "hidden_count": 0}, datetime(2026, 12, 7), results, "warning")
    assert "Aucun nouveau" in text and "luma" in text and "#1 A = #2 B" in text


def test_only_obvious_duplicates_are_auto_merged():
    def row(name, url, official=None):
        return {"name": name, "url": url, "official_url": official}
    assert dedup.is_obvious([row("Hack Lyon 2027", "a"), row("hack lyon", "b")])
    assert dedup.is_obvious([row("A", "same"), row("B", "same")])
    assert dedup.is_obvious([row("A", "a", "off"), row("B", "b", "off")])
    assert not dedup.is_obvious([row("A", "a"), row("B", "b")])
    assert not dedup.is_obvious([row("A", "a", None), row("B", "b", None)])
