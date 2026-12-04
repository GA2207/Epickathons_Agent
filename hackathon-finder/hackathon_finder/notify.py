"""Notifications : Telegram et/ou mail, choisis par NOTIFY_CHANNELS dans .env.

Usage (message de test) : .venv/bin/python -m hackathon_finder.notify "Bonjour"
"""

import html
import os
import re
import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

import httpx

from . import config  # noqa: F401  (charge .env)

TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"
TELEGRAM_DOC_API = "https://api.telegram.org/bot{token}/sendDocument"
TELEGRAM_MAX = 4096


class NotifyError(Exception):
    pass


def channels() -> list[str]:
    raw = os.getenv("NOTIFY_CHANNELS", "")
    return [c.strip().lower() for c in raw.split(",") if c.strip()]


def split_message(text: str, limit: int = TELEGRAM_MAX) -> list[str]:
    """Coupe aux sauts de ligne pour respecter la taille maximale d'un message Telegram."""
    parts: list[str] = []
    current = ""
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        while len(line) > limit:                      # ligne seule trop longue
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            parts.append(current)
            current = line
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def send_telegram(text: str, attachments: list[Path] | None = None) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        raise NotifyError("TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID manquant dans .env")
    parts = split_message(text)
    i = 0
    while i < len(parts):
        try:
            response = httpx.post(TELEGRAM_API.format(token=token), timeout=30, data={
                "chat_id": chat_id, "text": parts[i], "parse_mode": "HTML",
                "disable_web_page_preview": "true",
            })
        except httpx.HTTPError as exc:
            # Le message d'erreur d'httpx contient l'URL, donc le jeton : on ne le recopie pas.
            raise NotifyError(f"Telegram injoignable ({type(exc).__name__})") from None
        data = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
        if not data.get("ok"):
            raise NotifyError(f"Telegram a refusé le message : {data.get('description', response.status_code)}")
        i += 1
    files = attachments or []
    i = 0
    while i < len(files):
        try:
            with open(files[i], "rb") as handle:
                response = httpx.post(TELEGRAM_DOC_API.format(token=token), timeout=120,
                                      data={"chat_id": chat_id},
                                      files={"document": (files[i].name, handle, "application/pdf")})
        except httpx.HTTPError as exc:
            raise NotifyError(f"Telegram injoignable ({type(exc).__name__})") from None
        if not response.json().get("ok"):
            raise NotifyError(f"Telegram a refusé le fichier : {response.json().get('description')}")
        i += 1


def to_plain(text: str) -> str:
    """Version texte brut : sans balises HTML, entités décodées."""
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def to_html(text: str) -> str:
    """Le message utilise le même HTML simple que Telegram (<b>, <i>, <a>) : on garde les sauts de ligne."""
    body = text.replace("\n", "<br>\n")
    return f'<html><body style="font-family: sans-serif; line-height: 1.5">{body}</body></html>'


def build_mail(text: str, subject: str, sender: str, recipients: list[str],
               attachments: list[Path] | None = None) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"Epickathons Agent <{sender}>"
    message["To"] = ", ".join(recipients)
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    message.set_content(to_plain(text))
    message.add_alternative(to_html(text), subtype="html")
    files = attachments or []
    i = 0
    while i < len(files):
        message.add_attachment(files[i].read_bytes(), maintype="application", subtype="pdf",
                               filename=files[i].name)
        i += 1
    return message


def send_mail(text: str, subject: str, attachments: list[Path] | None = None) -> None:
    host = os.getenv("MAIL_SMTP_HOST", "")
    port = int(os.getenv("MAIL_SMTP_PORT", "587"))
    user = os.getenv("MAIL_USER", "")
    password = os.getenv("MAIL_PASSWORD", "")
    sender = os.getenv("MAIL_FROM", "") or user
    recipients = [r.strip() for r in os.getenv("MAIL_TO", "").split(",") if r.strip()]
    if not (host and user and password and sender and recipients):
        raise NotifyError("MAIL_SMTP_HOST, MAIL_USER, MAIL_PASSWORD ou MAIL_TO manquant dans .env")
    context = ssl.create_default_context()
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=30, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=30)
        with server:
            if port != 465:
                server.starttls(context=context)     # jamais de mot de passe en clair
            server.login(user, password)
            server.send_message(build_mail(text, subject, sender, recipients, attachments))
    except smtplib.SMTPAuthenticationError:
        raise NotifyError("identifiant ou mot de passe refusé (mot de passe pour app ?)") from None
    except (smtplib.SMTPException, OSError) as exc:
        raise NotifyError(f"envoi impossible ({type(exc).__name__} : {exc})") from None


def send(text: str, subject: str = "Epickathons Agent",
         attachments: list[Path] | None = None) -> list[str]:
    """Envoie sur chaque canal activé. Renvoie les erreurs (une panne ne bloque pas l'autre canal)."""
    errors: list[str] = []
    wanted = channels()
    i = 0
    while i < len(wanted):
        try:
            if wanted[i] == "telegram":
                send_telegram(text, attachments)
            elif wanted[i] == "mail":
                send_mail(text, subject, attachments)
            else:
                raise NotifyError(f"canal inconnu : {wanted[i]}")
        except NotifyError as exc:
            errors.append(f"{wanted[i]} : {exc}")
        i += 1
    return errors


def escape(text: str) -> str:
    """À utiliser sur tout texte venant du web avant de l'insérer dans un message HTML."""
    return html.escape(text, quote=False)


def main() -> int:
    text = " ".join(sys.argv[1:]) or "Test"
    if not channels():
        print("Aucun canal : NOTIFY_CHANNELS est vide dans .env")
        return 1
    errors = send(f"🤖 <b>Epickathons Agent</b>\n{escape(text)}", "Epickathons Agent : message de test")
    for error in errors:
        print(f"ERREUR {error}", file=sys.stderr)
    if not errors:
        print(f"Envoyé sur : {', '.join(channels())}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
