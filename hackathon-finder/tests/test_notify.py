from hackathon_finder import notify


def test_split_respects_limit_and_keeps_everything():
    text = "\n".join(f"ligne {i} " + "x" * 50 for i in range(200))
    parts = notify.split_message(text, limit=500)
    assert all(len(p) <= 500 for p in parts)
    assert "\n".join(parts) == text


def test_split_cuts_a_single_huge_line():
    parts = notify.split_message("a" * 1200, limit=500)
    assert [len(p) for p in parts] == [500, 500, 200]


def test_escape_web_text():
    assert notify.escape("<script> & co") == "&lt;script&gt; &amp; co"


def test_channels(monkeypatch):
    monkeypatch.setenv("NOTIFY_CHANNELS", " Telegram , mail ")
    assert notify.channels() == ["telegram", "mail"]
    monkeypatch.setenv("NOTIFY_CHANNELS", "")
    assert notify.channels() == []


def test_unknown_channel_is_reported_not_raised(monkeypatch):
    monkeypatch.setenv("NOTIFY_CHANNELS", "pigeon")
    assert notify.send("x") == ["pigeon : canal inconnu : pigeon"]


def test_mail_has_text_and_html_versions():
    m = notify.build_mail("🤖 <b>Titre</b>\nA &amp; B", "Sujet", "agent@example.fr", ["a@example.fr", "b@example.fr"])
    assert m["To"] == "a@example.fr, b@example.fr"
    plain = m.get_body(("plain",)).get_content()
    html_part = m.get_body(("html",)).get_content()
    assert "Titre\nA & B" in plain and "<b>" not in plain
    assert "<b>Titre</b><br>" in html_part


def test_mail_uses_tls_and_login(monkeypatch):
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            calls.append(("connect", host, port))
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        def starttls(self, context):
            calls.append("starttls")
        def login(self, user, password):
            calls.append(("login", user))
        def send_message(self, message):
            calls.append(("send", message["To"]))

    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSMTP)
    for key, value in {"MAIL_SMTP_HOST": "smtp.example.fr", "MAIL_SMTP_PORT": "587", "MAIL_USER": "u@example.fr",
                       "MAIL_PASSWORD": "secret", "MAIL_FROM": "", "MAIL_TO": "d@example.fr"}.items():
        monkeypatch.setenv(key, value)
    notify.send_mail("x", "s")
    assert calls == [("connect", "smtp.example.fr", 587), "starttls", ("login", "u@example.fr"),
                     ("send", "d@example.fr")]


def test_missing_mail_config_is_reported(monkeypatch):
    monkeypatch.setenv("NOTIFY_CHANNELS", "mail")
    monkeypatch.setenv("MAIL_PASSWORD", "")
    errors = notify.send("x")
    assert len(errors) == 1 and "manquant" in errors[0]


def test_mail_carries_pdf_attachment(tmp_path):
    pdf = tmp_path / "rapport.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    m = notify.build_mail("x", "s", "a@example.fr", ["b@example.fr"], [pdf])
    parts = [p for p in m.iter_attachments()]
    assert [p.get_filename() for p in parts] == ["rapport.pdf"]
    assert parts[0].get_content_type() == "application/pdf"
    assert parts[0].get_content() == b"%PDF-1.4 test"
