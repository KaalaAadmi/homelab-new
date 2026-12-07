"""Shared types."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Kind(str, Enum):
    MOVIE = "movie"
    SERIES = "series"
    ANIME = "anime"
    MUSIC = "music"
    BOOK = "book"
    COMIC = "comic"
    MANGA = "manga"

    @property
    def label(self) -> str:
        return {
            "movie": "Film", "series": "Series", "anime": "Anime", "music": "Album",
            "book": "Book", "comic": "Comic", "manga": "Manga",
        }[self.value]

    @property
    def app(self) -> str:
        return {
            "movie": "seerr", "series": "seerr", "anime": "seerr", "music": "lidarr",
            "book": "chaptarr", "comic": "mylar", "manga": "suwayomi",
        }[self.value]


class Status(str, Enum):
    REQUESTED = "requested"       # sent to the app, nothing downloaded yet
    DOWNLOADING = "downloading"   # partly there
    AVAILABLE = "available"       # on disk
    FAILED = "failed"
    DELETED = "deleted"           # was on disk, now gone


@dataclass
class Result:
    """One search result, in the same shape whatever app it came from."""
    kind: Kind
    ref: str                      # the app's id for it, e.g. "movie:603" or a Lidarr foreignAlbumId
    title: str
    year: int | None = None
    subtitle: str = ""            # artist, author, publisher, source...
    overview: str = ""
    image: str | None = None      # a public image URL, if there is one
    in_library: bool = False      # already requested or downloaded
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def display(self) -> str:
        return f"{self.title} ({self.year})" if self.year else self.title


@dataclass
class Requester:
    discord_id: int | None
    name: str
    seerr_user_id: int | None = None
    source: str = "discord"       # discord, seerr, yeti
    yeti_user_id: str | None = None  # the person in YETI, when the request came through YETI


@dataclass
class Release:
    """One downloadable version of a film or a whole season, as Radarr or Sonarr see it.
    Only versions the quality profile accepts (size caps included) are ever shown."""
    guid: str
    indexer_id: int
    title: str
    size: int
    quality: str
    indexer: str = ""
    seeders: int | None = None
    languages: list[str] = field(default_factory=list)
    group: str = ""
    score: int = 0
    full_season: bool = False
    best: bool = False            # the one Radarr/Sonarr would pick by itself

    @property
    def codec(self) -> str:
        t = self.title.lower()
        if re.search(r"x\.?265|h\.?265|hevc", t):
            return "x265"
        if "av1" in t:
            return "AV1"
        return ""


class RequestError(Exception):
    """Something the person should be told about, in plain words."""
