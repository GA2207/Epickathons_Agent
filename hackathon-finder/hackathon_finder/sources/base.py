"""Client HTTP « poli » partagé par tous les scrapers."""

import ipaddress
import socket
import time
from urllib.parse import urlparse

import httpx

from ..config import Settings
from ..models import Hackathon

# Certains sites renvoient une page vide aux user-agents qui ne ressemblent pas à un navigateur.
BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0 Safari/537.36"
)


def refuse_private_hosts(request: httpx.Request) -> None:
    """Refuse localhost et le réseau local, y compris après une redirection."""
    try:
        infos = socket.getaddrinfo(request.url.host, None)
    except (OSError, UnicodeError) as exc:
        raise httpx.ConnectError(f"nom introuvable : {request.url.host}", request=request) from exc
    i = 0
    while i < len(infos):
        if not ipaddress.ip_address(infos[i][4][0].split("%")[0]).is_global:
            raise httpx.UnsupportedProtocol(f"adresse privée : {request.url.host}", request=request)
        i += 1


class PoliteClient:
    """Attend `delay` secondes entre deux requêtes vers le même domaine."""

    def __init__(self, settings: Settings) -> None:
        self.delay = settings.request_delay_seconds
        self._last_call: dict[str, float] = {}
        self._http = httpx.Client(
            headers={"User-Agent": BROWSER_UA, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"},
            timeout=30,
            follow_redirects=True,
            event_hooks={"request": [refuse_private_hosts]},
        )

    def _wait(self, url: str) -> None:
        host = urlparse(url).netloc
        last = self._last_call.get(host)
        if last is not None:
            remaining = self.delay - (time.monotonic() - last)
            if remaining > 0:
                time.sleep(remaining)
        self._last_call[host] = time.monotonic()

    def get(self, url: str, **kwargs) -> httpx.Response:
        self._wait(url)
        response = self._http.get(url, **kwargs)
        response.raise_for_status()
        return response

    def close(self) -> None:
        self._http.close()


class Source:
    """Une source = un site. Chaque sous-classe implémente fetch()."""

    name = "base"

    def fetch(self, client: PoliteClient) -> list[Hackathon]:
        raise NotImplementedError
