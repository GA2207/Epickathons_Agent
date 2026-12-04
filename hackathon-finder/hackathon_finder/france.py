"""Outils pour reconnaître un lieu en France et un vrai hackathon dans un titre."""

import re

from .models import strip_accents

# Villes et mots-clés qui indiquent un lieu en France (texte libre type Devpost).
FRENCH_LOCATION_KEYWORDS = [
    "france", "paris", "lyon", "marseille", "toulouse", "nice", "nantes",
    "montpellier", "strasbourg", "bordeaux", "lille", "rennes", "reims",
    "grenoble", "dijon", "angers", "nimes", "clermont-ferrand", "le havre",
    "saint-etienne", "toulon", "brest", "tours", "amiens", "limoges",
    "perpignan", "metz", "besancon", "orleans", "rouen", "mulhouse", "caen",
    "nancy", "avignon", "poitiers", "pau", "la rochelle", "cannes", "antibes",
    "sophia antipolis", "valbonne", "saclay", "station f", "ile-de-france",
]

# Ce qui ressemble vraiment à un hackathon (pas « HackerX » ni une soirée networking).
HACKATHON_PATTERN = re.compile(
    r"hackathon|hackaton|datathon|buildathon|codathon|ideathon|makeathon"
    r"|game ?jam|hack ?days?\b|hack ?night|hack ?week",
    re.IGNORECASE,
)


def looks_french(location: str | None) -> bool:
    if not location:
        return False
    text = strip_accents(location).lower()
    i = 0
    while i < len(FRENCH_LOCATION_KEYWORDS):
        if re.search(rf"\b{re.escape(FRENCH_LOCATION_KEYWORDS[i])}\b", text):
            return True
        i += 1
    return False


def looks_like_hackathon(*texts: str | None) -> bool:
    i = 0
    while i < len(texts):
        if texts[i] and HACKATHON_PATTERN.search(texts[i]):
            return True
        i += 1
    return False
