from .base import PoliteClient, Source
from .devpost import DevpostSource
from .eventbrite import EventbriteSource
from .luma import LumaSource
from .mlh import MlhSource

ALL_SOURCES: list[Source] = [DevpostSource(), MlhSource(), EventbriteSource(), LumaSource()]

__all__ = ["ALL_SOURCES", "PoliteClient", "Source"]
