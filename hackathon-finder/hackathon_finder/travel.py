"""Coût estimé d'un déplacement depuis Nice, par personne.

Ce sont des ORDRES DE GRANDEUR (relevés le 02/12/2026), pas des prix de billets.
Les durées et tarifs « estimé » n'ont pas été vérifiés auprès des transporteurs.

Usage : .venv/bin/python -m hackathon_finder.travel
"""

import math
import re
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date

import httpx

from .config import Settings, load_settings
from .db import connect, list_upcoming
from .models import EventFormat, Hackathon, normalize_name

GEO_API = "https://geo.api.gouv.fr/communes"
# Lieux connus qui ne sont pas des communes.
PLACE_ALIASES = {"sophia antipolis": "Valbonne", "marne la vallee": "Champs-sur-Marne"}

CACHE_SCHEMA = """CREATE TABLE IF NOT EXISTS places (
    query TEXT PRIMARY KEY, lat REAL NOT NULL, lon REAL NOT NULL, population INTEGER NOT NULL)"""


@dataclass(frozen=True)
class Hub:
    name: str
    lat: float
    lon: float
    train_hours: float              # Nice -> gare, aller simple
    train_return: float             # aller-retour, €
    flight_return: float | None     # aller-retour, € ; None = pas de vol direct retenu


# Durées relevées pour Paris, Lyon, Marseille, Toulouse ; les autres sont estimées.
# Vols : lignes de la liste de l'aéroport de Nice (Bordeaux : Volotea, à confirmer).
# Prix : moyennes ou exemples relevés quand ils existent, estimés sinon.
HUBS = [
    Hub("Marseille", 43.303, 5.380, 2.6, 70, None),
    Hub("Toulon", 43.128, 5.929, 1.8, 50, None),
    Hub("Montpellier", 43.605, 3.880, 4.4, 100, None),
    Hub("Lyon", 45.760, 4.860, 4.6, 120, None),
    Hub("Grenoble", 45.191, 5.714, 5.5, 120, None),
    Hub("Toulouse", 43.611, 1.454, 6.9, 130, 130),
    Hub("Paris", 48.857, 2.347, 5.7, 180, 125),
    Hub("Bordeaux", 44.826, -0.556, 8.5, 180, 165),
    Hub("Nantes", 47.217, -1.542, 9.5, 190, 165),
    Hub("Rennes", 48.103, -1.672, 9.0, 190, 160),
    Hub("Lille", 50.638, 3.076, 7.5, 190, 140),
    Hub("Strasbourg", 48.585, 7.735, 9.0, 190, 125),
    Hub("Dijon", 47.323, 5.027, 6.5, 150, None),
    Hub("Orléans", 47.908, 1.904, 7.5, 190, None),
    Hub("Nancy", 48.690, 6.174, 8.5, 190, None),
    Hub("Metz", 49.110, 6.177, 9.0, 190, None),
]

FLIGHT_DOOR_HOURS = 4.5             # accès, contrôles, vol, sortie
LOCAL_KM = 60                       # en dessous : bus ou TER, sans hôtel
LOCAL_DAY_COST = 6.0
LOCAL_SPEED = 70.0                  # km/h entre le hub et la ville
LOCAL_RETURN_PER_KM = 0.30          # aller-retour
LAST_MILE_KM = 10


@dataclass(frozen=True)
class Place:
    lat: float
    lon: float
    population: int


@dataclass(frozen=True)
class Estimate:
    mode: str                       # local | train | plane | online
    transport: float
    nights: int
    hotel: float
    hours: float                    # aller simple, porte à porte
    train_alternative: float | None = None      # transport en train quand l'avion est retenu
    train_hours: float | None = None

    @property
    def total(self) -> float:
        return self.transport + self.hotel


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a = (math.sin(math.radians(lat2 - lat1) / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
         * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))


def first_city(city: str) -> str:
    """« Paris, Guyancourt » -> « Paris » ; « Changé (Laval) » -> « Changé »."""
    return re.split(r"[,(/;]", city)[0].strip()


def geocode(conn: sqlite3.Connection, city: str) -> Place | None:
    name = first_city(city)
    name = PLACE_ALIASES.get(normalize_name(name), name)
    conn.execute(CACHE_SCHEMA)
    row = conn.execute("SELECT * FROM places WHERE query = ?", (name,)).fetchone()
    if row is not None:
        return Place(row["lat"], row["lon"], row["population"])
    attempts = 0
    while attempts < 3:
        attempts += 1
        try:
            found = httpx.get(GEO_API, timeout=20, params={
                "nom": name, "fields": "nom,centre,population", "boost": "population", "limit": 5,
            }).raise_for_status().json()
        except (httpx.HTTPError, ValueError):
            continue
        # Nom exact uniquement : mieux vaut « à estimer » qu'une autre commune.
        exact = [f for f in found if normalize_name(f["nom"]) == normalize_name(name)]
        if not exact:
            return None
        best = max(exact, key=lambda f: f.get("population", 0))
        lon, lat = best["centre"]["coordinates"]
        place = Place(lat, lon, best.get("population", 0))
        with conn:
            conn.execute("INSERT OR REPLACE INTO places VALUES (?, ?, ?, ?)",
                         (name, lat, lon, place.population))
        return place
    return None


def last_mile(hub: Hub, place: Place) -> tuple[float, float]:
    """(heures aller simple, € aller-retour) entre le hub et la ville."""
    km = distance_km(hub.lat, hub.lon, place.lat, place.lon)
    if km <= LAST_MILE_KM:
        return 0.0, 0.0
    return km / LOCAL_SPEED + 0.3, km * LOCAL_RETURN_PER_KM


def best_train(place: Place) -> tuple[float, float]:
    options: list[tuple[float, float]] = []
    i = 0
    while i < len(HUBS):
        hours, cost = last_mile(HUBS[i], place)
        options.append((HUBS[i].train_hours + hours, HUBS[i].train_return + cost))
        i += 1
    return min(options)


def best_flight(place: Place, transfers: float) -> tuple[float, float] | None:
    options: list[tuple[float, float]] = []
    i = 0
    while i < len(HUBS):
        hub = HUBS[i]
        i += 1
        if hub.flight_return is not None:
            hours, cost = last_mile(hub, place)
            options.append((FLIGHT_DOOR_HOURS + hours, hub.flight_return + transfers + cost))
    return min(options) if options else None


def hotel_price(place: Place, city: str, settings: Settings) -> float:
    if normalize_name(first_city(city)) == "paris":
        return settings.hotel_paris
    return settings.hotel_big_city if place.population >= 200_000 else settings.hotel_other


def estimate(h: Hackathon, place: Place | None, settings: Settings) -> Estimate | None:
    """None = impossible à estimer (ville ou date inconnue)."""
    if h.event_format == EventFormat.ONLINE:
        return Estimate("online", 0.0, 0, 0.0, 0.0)
    if place is None or h.start_date is None or not h.city:
        return None
    days = ((h.end_date or h.start_date) - h.start_date).days + 1
    km = distance_km(settings.campus_lat, settings.campus_lon, place.lat, place.lon)
    if km <= LOCAL_KM:
        return Estimate("local", LOCAL_DAY_COST * days, 0, 0.0, km / 40 + 0.3)

    train_hours, train_cost = best_train(place)
    mode, hours, cost = "train", train_hours, train_cost
    alternative = None
    if train_hours >= settings.plane_from_train_hours:
        flight = best_flight(place, settings.airport_transfers)
        # Avion seulement s'il fait vraiment gagner du temps.
        if flight is not None and flight[0] < train_hours - 0.5:
            mode, hours, cost = "plane", flight[0], flight[1]
            alternative = train_cost
    # La veille est comptée si on ne peut pas arriver le matin même.
    nights = days - 1 + (1 if hours > settings.same_morning_hours else 0)
    return Estimate(mode, cost, nights, nights * hotel_price(place, h.city, settings), hours,
                    alternative, train_hours if mode == "plane" else None)


def main() -> int:
    settings = load_settings()
    conn = connect(settings.db_path)
    events = list_upcoming(conn, date.today())
    n = settings.students
    unknown = 0
    print(f"Estimations par personne depuis {settings.campus_name}, hors repas (pas des prix de billets)")
    i = 0
    while i < len(events):
        h = events[i]
        i += 1
        place = geocode(conn, h.city) if h.city else None
        e = estimate(h, place, settings)
        label = f"{h.start_date}  {(h.city or '?')[:22]:<22} {h.name[:45]:<45}"
        if e is None:
            unknown += 1
            print(f"{label} à estimer")
            continue
        extra = ""
        if e.train_alternative is not None:
            extra = f" (train : {e.train_alternative:.0f} €, {e.train_hours:.1f} h)"
        group = f" | x{n} = {e.total * n:.0f} €" if n > 1 else ""
        print(f"{label} {e.total:>4.0f} € = {e.mode} {e.transport:.0f} + {e.nights} nuit(s) "
              f"{e.hotel:.0f}{extra}{group}")
    print(f"{len(events)} événements, {unknown} à estimer")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
