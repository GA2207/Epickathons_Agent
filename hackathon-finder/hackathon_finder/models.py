"""Modèle de données commun à toutes les sources (scrapers, agent web, LLM)."""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from enum import Enum


class EventFormat(str, Enum):
    ONSITE = "onsite"
    ONLINE = "online"
    HYBRID = "hybrid"
    UNKNOWN = "unknown"


# Mots retirés du nom avant de calculer la clé de dédoublonnage :
# « Hackathon IA Nice 2027 » et « IA Nice » doivent donner la même clé.
_NOISE_WORDS = {"hackathon", "hack", "edition", "the", "le", "la", "les", "de", "du", "des"}


@dataclass
class Hackathon:
    name: str
    url: str
    source: str
    start_date: date | None = None
    end_date: date | None = None
    registration_deadline: date | None = None
    city: str | None = None
    country: str | None = "France"
    event_format: EventFormat = EventFormat.UNKNOWN
    open_to_students: bool | None = None
    registration_fee: float | None = None
    theme: str | None = None
    description: str | None = None
    sources: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.url and self.url not in self.sources:
            self.sources.append(self.url)

    @property
    def dedup_key(self) -> str:
        """Clé identique pour un même événement trouvé sur plusieurs sites."""
        return f"{self.event_key}{normalize_name(self.city or '')}"

    @property
    def event_key(self) -> str:
        """Début de la clé, sans la ville : un même nom peut avoir lieu dans plusieurs villes."""
        day = self.start_date.isoformat() if self.start_date else "nodate"
        return f"{normalize_name(self.name)}|{day}|"


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def normalize_name(name: str) -> str:
    """« Hackathon IA – Nice 2027 ! » -> « ia nice »."""
    text = strip_accents(name).lower()
    text = re.sub(r"\b(19|20)\d{2}\b", " ", text)      # années
    text = re.sub(r"[^a-z0-9]+", " ", text)             # ponctuation
    words = text.split()
    kept: list[str] = []
    i = 0
    while i < len(words):
        if words[i] not in _NOISE_WORDS:
            kept.append(words[i])
        i += 1
    return " ".join(kept)
