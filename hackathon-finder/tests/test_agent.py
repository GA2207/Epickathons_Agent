"""Tests de l'agent sans réseau ni appel à l'API."""

from datetime import date

import httpx
import pytest

from hackathon_finder import agent
from hackathon_finder.models import EventFormat
from hackathon_finder.sources.base import refuse_private_hosts

TODAY = date(2026, 12, 2)


def _event(**changes) -> agent.ExtractedEvent:
    values = {
        "name": "Hack Nice", "url": "https://site.fr/hack", "start_date": "2027-03-12",
        "end_date": "2027-03-14", "registration_deadline": None, "city": "Nice",
        "country": "FR", "event_format": EventFormat.ONSITE, "open_to_students": True,
        "registration_fee_eur": 0, "theme": None, "summary": None,
    }
    return agent.ExtractedEvent(**{**values, **changes})


PAGE = agent.Page(url="https://site.fr/agenda", text="", marked="", links=["https://site.fr/hack"])


def test_valid_event_is_kept():
    h = agent.to_hackathon(_event(), PAGE, TODAY)
    assert h is not None
    assert h.url == "https://site.fr/hack"
    assert h.end_date == date(2027, 3, 14)


def test_past_undated_or_foreign_events_are_rejected():
    assert agent.to_hackathon(_event(start_date="2026-03-12", end_date="2026-03-14"), PAGE, TODAY) is None
    assert agent.to_hackathon(_event(start_date=None), PAGE, TODAY) is None
    assert agent.to_hackathon(_event(start_date="mars 2027"), PAGE, TODAY) is None
    assert agent.to_hackathon(_event(country="BE"), PAGE, TODAY) is None
    assert agent.to_hackathon(_event(country=None), PAGE, TODAY) is None


def test_french_online_event_is_kept():
    h = agent.to_hackathon(_event(city=None, event_format=EventFormat.ONLINE), PAGE, TODAY)
    assert h is not None and h.event_format == EventFormat.ONLINE


def test_invented_url_is_replaced_by_the_page():
    h = agent.to_hackathon(_event(url="https://invente.fr"), PAGE, TODAY)
    assert h is not None and h.url == PAGE.url


def test_blocked_domains():
    assert agent.is_blocked("https://www.linkedin.com/events/1")
    assert agent.is_blocked("ftp://site.fr")
    assert not agent.is_blocked("https://netflix.com/hackathon")   # finit par « x.com »


def test_queries_cross_year():
    queries = agent.build_queries(TODAY)
    assert "hackathon Nice 2027" in queries
    assert "hackathon France décembre 2026" in queries
    assert "hackathon France mai 2027" in queries
    assert "hackathon en ligne France 2027" in queries
    assert len(queries) == 33


def test_parse_page_keeps_links_and_json_ld():
    html = ('<script>var x=1</script><script type="application/ld+json">{"startDate":"2027-01-01"}</script>'
            '<a href="/hack#top">Hackathon</a><a href="mailto:a@b.fr">m</a>')
    page = agent.parse_page("https://site.fr/", html)
    assert page.links == ["https://site.fr/hack"]
    assert "2027-01-01" in page.text and "var x" not in page.text


def test_parse_page_survives_nested_removed_tags():
    page = agent.parse_page("https://site.fr/", "<svg><style>a{}</style></svg><p>Hackathon</p>")
    assert "Hackathon" in page.text


def test_links_are_marked_only_in_marked_text():
    page = agent.parse_page("https://site.fr/", '<a href="/a">Hack A</a> <a href="/b">Hack B</a>')
    assert page.links == ["https://site.fr/a", "https://site.fr/b"]
    assert "Hack B [L1]" in page.marked
    assert "[L" not in page.text                    # les citations se vérifient sur ce texte


def test_long_page_is_fully_covered():
    text = "".join(str(i % 10) for i in range(agent.CHUNK_CHARS * 2 + 500))
    parts = agent.split_text(text)
    rebuilt = parts[0]
    i = 1
    while i < len(parts):
        rebuilt += parts[i][agent.CHUNK_OVERLAP:]
        i += 1
    assert rebuilt == text and agent.is_complete(text)
    assert not agent.is_complete("x" * (agent.CHUNK_CHARS * agent.MAX_CHUNKS))


def test_private_addresses_are_refused():
    i = 0
    urls = ["http://127.0.0.1/", "http://192.168.1.1/", "http://localhost:8080/", "http://[::1]/"]
    while i < len(urls):
        with pytest.raises(httpx.UnsupportedProtocol):
            refuse_private_hosts(httpx.Request("GET", urls[i]))
        i += 1


def test_refusals_are_not_retried():
    request = httpx.Request("GET", "https://site.fr")

    def status(code):
        return httpx.HTTPStatusError("", request=request, response=httpx.Response(code))

    assert not agent.is_temporary(status(403))
    assert not agent.is_temporary(status(404))
    assert agent.is_temporary(status(503))
    assert agent.is_temporary(httpx.ConnectTimeout(""))
    assert not agent.is_temporary(httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]"))
