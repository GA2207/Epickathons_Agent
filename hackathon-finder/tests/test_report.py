from pypdf import PdfReader

from hackathon_finder import report


def _event(i, **changes):
    values = {"name": f"Hack <{i}> & co", "url": "https://h.fr/?a=1&b=2", "official_url": None,
              "start_date": "2027-02-12", "end_date": "2027-02-14", "registration_deadline": "2027-01-30",
              "city": "Saint-Étienne", "event_format": "onsite", "eligibility": "students",
              "verification": "verified", "theme": "IA — santé",
              "cost_from_campus": {"mode": "plane", "transport": 165, "nights": 2, "hotel": 280,
                                   "total": 445, "hours": 4.5, "train_alternative": 180}}
    return {**values, **changes}


def test_report_contains_every_event_with_accents(tmp_path):
    events = [_event(i) for i in range(60)] + [_event(99, cost_from_campus=None, event_format="online",
                                                       city=None, verification="to_check")]
    data = {"generated_at": "2026-12-07T13:40:00", "campus": "Epitech Nice", "cost_note": "estimation",
            "hidden_count": 4, "events": events}
    path = report.build(data, tmp_path / "r.pdf")
    reader = PdfReader(path)
    text = "".join(page.extract_text() for page in reader.pages)
    assert len(reader.pages) >= 3
    assert "Hack <0> & co" in text and "Hack <99> & co" in text
    assert "Saint-Étienne" in text and "445 €" in text and "À vérifier" in text and "à estimer" in text
