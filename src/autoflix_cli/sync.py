"""``autoflix --sync``: download the new episodes of the followed seasons.

The watchlist lives in the settings (``watchlist``), one entry per followed
season, added from the menus ("🔔 Follow this season") or by hand::

    {
        "provider": "anime-sama",
        "title": "One Piece",
        "url": "/catalogue/one-piece/",   # path: the site's domain changes
        "season": "latest",               # or a season title, e.g. "Saison 2"
        "lang": "vostfr",
        "folder": "One Piece (1999) [tmdbid-37854]"   # in library_dir
    }

``"latest"`` follows the two highest numbered seasons ("Saga 12", "Saison 3"):
a new season is picked up as soon as the site lists it, and the end of the
previous one is not missed. Episodes already in the library are skipped, so
a run only downloads what is new; an episode that fails (not released yet,
no working source) is simply tried again on the next run.

Meant for a scheduler (cron...): never asks anything, one run at a time.
"""

import fcntl
import re
from datetime import datetime
from urllib.parse import urlparse

from rich.markup import escape

from . import jellyfin, proxy
from .cli_utils import (
    console,
    print_divider,
    print_error,
    print_header,
    print_info,
    print_success,
    print_warning,
)
from .handlers.language_pref import pick_language_auto
from .handlers.playback import absolute_episode_start, download_episodes
from .scraping import anime_sama
from .scraping.utils import NoEpisodesFoundError
from .tracker import tracker

LATEST = "latest"
SUPPORTED_PROVIDERS = ("anime-sama",)

# "Saga 12 Elbaf [...]", "Saison 3", "Season 2" -> 12, 3, 2
_NUMBERED_SEASON = re.compile(r"^\s*(?:saga|saison|season)\s*(\d+)", re.IGNORECASE)


def season_key(title: str) -> str:
    """Comparable season title: the range in brackets changes as episodes
    come out (``"Saga 12 Elbaf [Episode 1156 à ...]"`` -> ``"saga 12 elbaf"``)."""
    return re.sub(r"\s+", " ", (title or "").split("[")[0]).strip().casefold()


def site_path(url: str) -> str:
    """Path (and query) of a provider URL, kept instead of its domain."""
    parsed = urlparse(url)
    return parsed.path + (f"?{parsed.query}" if parsed.query else "")


def pick_seasons(seasons: list, wanted: str) -> list:
    """Seasons of a series a watchlist entry asks for."""
    if wanted == LATEST:
        numbered = [s for s in seasons if _NUMBERED_SEASON.match(s.title)]
        numbered.sort(key=lambda s: int(_NUMBERED_SEASON.match(s.title)[1]))
        return numbered[-2:]
    key = season_key(wanted)
    return [s for s in seasons if season_key(s.title) == key]


def describe(entry: dict) -> str:
    """One line for menus and logs."""
    season = "latest season" if entry.get("season") == LATEST else entry.get("season")
    return (
        f"{entry.get('title')} · {season} · {entry.get('lang', '?')} "
        f"({entry.get('provider')})"
    )


def _sync_anime_sama(entry: dict) -> dict:
    totals = {"done": [], "skipped": [], "failed": [], "moved": []}
    series = anime_sama.get_series(
        anime_sama.website_origin.rstrip("/") + site_path(entry["url"])
    )
    seasons = pick_seasons(series.seasons, entry.get("season") or LATEST)
    if not seasons:
        print_warning(f"Season '{escape(entry.get('season', ''))}' not found.")
        return totals

    for access in seasons:
        print_info(f"Season [cyan]{escape(access.title)}[/cyan]")
        try:
            season = anime_sama.get_season(access.url, resolve_links=False)
        except NoEpisodesFoundError:
            print_info("No episode out yet.")
            continue
        langs = list(season.episodes)
        lang = entry.get("lang")
        if lang not in langs:
            lang = pick_language_auto(langs)
        if lang is None:
            print_warning(f"No episodes in the followed version ({', '.join(langs)}).")
            continue
        episodes = season.episodes[lang]
        result = download_episodes(
            series_title=series.title,
            season_title=season.title,
            episodes=episodes,
            resolve_players=anime_sama.resolve_players,
            headers={"Referer": anime_sama.website_origin},
            first_episode=absolute_episode_start(access.title, len(episodes)),
            season_number=entry.get("season_number"),
            library_folder=entry.get("folder"),
            interactive=False,
            refresh=False,
        )
        for key in totals:
            totals[key] += result[key]
    return totals


def run_sync() -> int:
    """Run every watchlist entry once. Returns the process exit code."""
    lock_path = tracker.data_dir / "sync.lock"
    tracker.data_dir.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print_warning("A sync is already running.")
            return 0
        return _run_locked()


def _run_locked() -> int:
    print_header("🔔 AutoFlix sync", datetime.now().strftime("%Y-%m-%d %H:%M"))
    watchlist = [w for w in tracker.get_watchlist() if w.get("provider") in SUPPORTED_PROVIDERS]
    if not watchlist:
        print_info("Nothing followed: use 🔔 Follow this season in the menus.")
        return 0
    if tracker.get_player() != "download":
        print_info("Downloads use the 'download' player whatever the default one.")

    anime_sama.get_website_url()
    proxy.start_proxy_server()

    summary, errors = [], 0
    for entry in watchlist:
        print_divider()
        console.print(f"[bold]{escape(describe(entry))}[/bold]")
        try:
            result = _sync_anime_sama(entry)
        except Exception as e:
            errors += 1
            print_error(f"{escape(entry.get('title', '?'))}: {e}")
            continue
        summary.append((entry, result))

    print_divider()
    moved = 0
    for entry, result in summary:
        moved += len(result["moved"])
        line = (
            f"{escape(entry.get('title', '?'))}: {len(result['done'])} downloaded, "
            f"{len(result['skipped'])} already there"
        )
        if result["failed"]:
            line += f", {len(result['failed'])} failed or not out yet"
        print_success(line)
    if moved:
        jellyfin.refresh_library()
    return 1 if errors and not summary else 0
