"""Configuration lue depuis le fichier .env (voir .env.example)."""

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass


@dataclass(frozen=True)
class Settings:
    db_path: Path
    # La clé ANTHROPIC_API_KEY est lue directement par le SDK Anthropic.
    claude_model: str
    # Campus de départ pour les estimations de trajet
    campus_name: str
    campus_lat: float
    campus_lon: float
    # Estimation des déplacements (par personne, en euros)
    students: int
    plane_from_train_hours: float
    same_morning_hours: float
    airport_transfers: float
    hotel_paris: float
    hotel_big_city: float
    hotel_other: float
    # Politesse envers les sites scrapés
    request_delay_seconds: float
    user_agent: str


def load_settings() -> Settings:
    return Settings(
        db_path=Path(os.getenv("DB_PATH", str(PROJECT_ROOT / "data" / "hackathons.db"))),
        claude_model=os.getenv("CLAUDE_MODEL", "claude-haiku-5-5"),
        campus_name=os.getenv("CAMPUS_NAME", "Epitech Nice"),
        campus_lat=float(os.getenv("CAMPUS_LAT", "43.7031")),
        campus_lon=float(os.getenv("CAMPUS_LON", "7.2661")),
        students=int(os.getenv("STUDENTS", "1")),
        plane_from_train_hours=float(os.getenv("PLANE_FROM_TRAIN_HOURS", "5")),
        same_morning_hours=float(os.getenv("SAME_MORNING_HOURS", "2")),
        airport_transfers=float(os.getenv("AIRPORT_TRANSFERS", "40")),
        hotel_paris=float(os.getenv("HOTEL_PARIS", "140")),
        hotel_big_city=float(os.getenv("HOTEL_BIG_CITY", "120")),
        hotel_other=float(os.getenv("HOTEL_OTHER", "90")),
        request_delay_seconds=float(os.getenv("REQUEST_DELAY_SECONDS", "2")),
        user_agent=os.getenv("USER_AGENT", "hackathon-finder/0.1"),
    )
