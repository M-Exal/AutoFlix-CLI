"""Batch downloads: naming, library folders, Jellyfin scan, watchlist sync."""

import io
import json
import os
from types import SimpleNamespace

import pytest

from autoflix_cli import jellyfin, sync
from autoflix_cli.handlers import anime_sama as anime_sama_handler
from autoflix_cli.handlers import playback
from autoflix_cli.scraping.objects import Episode, Player, SeasonAccess
from autoflix_cli.tracker import tracker

# --- naming ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("season", "episode", "first", "number", "expected"),
    [
        ("Saga 12 Elbaf", "Épisode 18", 1156, None, ("", "One Piece - S01E1173")),
        ("Saison 2", "Épisode 5", None, None, ("Saison 02", "One Piece - S02E05")),
        ("Season 1", "Episode 12", None, None, ("Saison 01", "One Piece - S01E12")),
        ("Films", "Film 3", None, None, ("", "One Piece - Films - Film 3")),
        ("Arc Wano", "Épisode 2", None, 3, ("Saison 03", "One Piece - S03E02")),
        # A second part restarts at episode 1: never SxxEyy, or it would
        # collide with the first part and be skipped as "already there".
        ("Saison 1 Partie 2", "Épisode 1", None, None,
         ("", "One Piece - Saison 1 Partie 2 - Épisode 1")),
    ],
)
def test_episode_naming(season, episode, first, number, expected):
    assert playback.episode_naming("One Piece", season, episode, first, number) == expected


def test_season_dir_reuses_an_existing_folder(tmp_path):
    (tmp_path / "Season 2").mkdir()
    assert playback._season_dir(str(tmp_path), "Saison 02") == str(tmp_path / "Season 2")
    assert playback._season_dir(str(tmp_path), "Saison 03") == str(tmp_path / "Saison 03")
    assert playback._season_dir(str(tmp_path), "") == str(tmp_path)


# --- library folder -------------------------------------------------------


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "Series"
    root.mkdir()
    tracker.data["library_dir"] = str(root)
    tracker.data["download_dir"] = str(tmp_path / "tmp")
    return root


def test_library_dir_matches_without_year_and_ids(library):
    (library / "One Piece (1999) [tmdbid-37854]").mkdir()
    found = playback._library_series_dir("One Piece")
    assert found == str(library / "One Piece (1999) [tmdbid-37854]")


def test_library_dir_is_never_created_without_asking(library):
    assert playback._library_series_dir("Frieren", interactive=False) is None
    assert list(library.iterdir()) == []


def test_library_dir_created_with_tmdb_id(library, monkeypatch):
    monkeypatch.setattr(playback, "select_from_list", lambda *a, **k: 0)
    monkeypatch.setattr(playback, "get_user_input", lambda *a, **k: "209867")
    found = playback._library_series_dir("Frieren")
    assert found == str(library / "Frieren [tmdbid-209867]")
    assert (library / "Frieren [tmdbid-209867]").is_dir()


def test_library_dir_kept_in_downloads_on_request(library, monkeypatch):
    monkeypatch.setattr(playback, "select_from_list", lambda *a, **k: 2)
    assert playback._library_series_dir("Frieren") is None
    assert list(library.iterdir()) == []


def test_named_library_folder_is_created(library):
    found = playback._library_series_dir("x", folder="Frieren [tmdbid-209867]")
    assert found == str(library / "Frieren [tmdbid-209867]")
    assert (library / "Frieren [tmdbid-209867]").is_dir()


# --- download_episodes ----------------------------------------------------


@pytest.fixture
def fake_download(monkeypatch):
    """Every episode downloads fine: play_video writes the target file."""
    source = SimpleNamespace(ok=True, embed_url="https://e/1", headers={})
    monkeypatch.setattr(playback.player, "is_supported", lambda url: True)
    monkeypatch.setattr(playback, "_probe_and_report", lambda s, h: ([source], []))
    monkeypatch.setattr(playback, "_refresh_if_stale", lambda s: s)
    calls = []

    def play_video(url, headers, title, resolved, player_code):
        calls.append(title)
        path = playback.download_path(title)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("video")
        return True

    monkeypatch.setattr(playback, "play_video", play_video)
    refreshes = []
    monkeypatch.setattr(playback.jellyfin, "refresh_library", lambda: refreshes.append(1))
    return SimpleNamespace(calls=calls, refreshes=refreshes)


def _episodes(*numbers):
    return [Episode(f"Épisode {n}", [Player("Lecteur 1", "https://e/1")]) for n in numbers]


def test_batch_goes_to_season_folder_and_scans(library, fake_download, tmp_path):
    (tmp_path / "tmp").mkdir()
    series = library / "Jujutsu Kaisen (2020) [tmdbid-95479]"
    (series / "Saison 02").mkdir(parents=True)
    (series / "Saison 02" / "Jujutsu Kaisen - S02E01.mp4").write_text("old")

    result = playback.download_episodes(
        "Jujutsu Kaisen", "Saison 2", _episodes(1, 2), lambda e: [], {}
    )

    assert result["skipped"] == ["Épisode 1"]
    assert result["moved"] == ["Épisode 2"]
    assert (series / "Saison 02" / "Jujutsu Kaisen - S02E02.mp4").read_text() == "video"
    assert list((tmp_path / "tmp").iterdir()) == []
    assert fake_download.calls == ["Jujutsu Kaisen - S02E02"]
    assert fake_download.refreshes == [1]


def test_batch_without_new_file_does_not_scan(library, fake_download):
    (library / "One Piece").mkdir()
    (library / "One Piece" / "One Piece - S01E1156.mp4").write_text("old")
    result = playback.download_episodes(
        "One Piece", "Saga 12 Elbaf", _episodes(1), lambda e: [], {}, first_episode=1156
    )
    assert result["skipped"] == ["Épisode 1"]
    assert fake_download.refreshes == []


def test_failed_episode_does_not_stop_the_batch(library, fake_download, monkeypatch):
    (library / "One Piece").mkdir()
    real = playback.play_video
    monkeypatch.setattr(
        playback, "play_video",
        lambda url, headers, title, resolved, player_code: (
            False if title.endswith("1157") else real(url, headers, title, resolved, player_code)
        ),
    )
    result = playback.download_episodes(
        "One Piece", "Saga 12", _episodes(1, 2, 3), lambda e: [], {},
        first_episode=1156, refresh=False,
    )
    assert result["failed"] == ["Épisode 2"]
    assert result["moved"] == ["Épisode 1", "Épisode 3"]
    assert fake_download.refreshes == []


# --- Jellyfin -------------------------------------------------------------


def test_jellyfin_not_configured_does_nothing(monkeypatch):
    monkeypatch.setattr(jellyfin.urllib.request, "urlopen", pytest.fail)
    assert jellyfin.refresh_library() is False


def test_jellyfin_refresh_sends_the_key(monkeypatch):
    tracker.data.update(jellyfin_url="http://jf:8096/", jellyfin_api_key="k3y")
    seen = {}

    class Response(io.BytesIO):
        status = 204

    def urlopen(request, timeout):
        seen.update(url=request.full_url, method=request.method,
                    auth=request.get_header("Authorization"))
        return Response()

    monkeypatch.setattr(jellyfin.urllib.request, "urlopen", urlopen)
    assert jellyfin.refresh_library() is True
    assert seen == {"url": "http://jf:8096/Library/Refresh", "method": "POST",
                    "auth": 'MediaBrowser Token="k3y"'}


# --- watchlist / sync -----------------------------------------------------


def test_watchlist_add_is_deduplicated_and_reloaded(tmp_path):
    entry = {"provider": "anime-sama", "url": "/catalogue/one-piece/", "season": "latest"}
    assert tracker.add_watch(dict(entry)) is True
    assert tracker.add_watch(dict(entry)) is False
    # Someone else (the menus, a hand edit) changed the file meanwhile.
    (tmp_path / "progress.json").write_text(
        json.dumps({"watchlist": [entry, {"provider": "anime-sama", "url": "/b/", "season": "x"}]})
    )
    tracker.remove_watch(0)
    assert tracker.get_watchlist() == [{"provider": "anime-sama", "url": "/b/", "season": "x"}]


def _seasons(*titles):
    return [SeasonAccess(t, f"https://as/{i}") for i, t in enumerate(titles)]


def test_pick_latest_seasons():
    seasons = _seasons(
        "Saga 1 East Blue [Episode 1 à 61]",
        "Saga 11 Egghead [Episode 1089 à 1155]",
        "Saga 12 Elbaf [Episode 1156 à ...]",
        "Saga 2 Alabasta [Episode 62 à 143]",
        "Films",
    )
    picked = [s.title for s in sync.pick_seasons(seasons, sync.LATEST)]
    assert picked == ["Saga 12 Elbaf [Episode 1156 à ...]"]


def test_pick_season_ignores_the_changing_range():
    seasons = _seasons("Saga 12 Elbaf [Episode 1156 à 1200]", "Saga 13 Foo")
    assert [s.title for s in sync.pick_seasons(seasons, "Saga 12 Elbaf")] == [
        "Saga 12 Elbaf [Episode 1156 à 1200]"
    ]


def test_site_path_drops_the_domain():
    assert sync.site_path("https://anime-sama.tv/catalogue/one-piece/") == "/catalogue/one-piece/"


def test_sync_downloads_followed_season(library, monkeypatch):
    tracker.data["watchlist"] = [{
        "provider": "anime-sama", "title": "One Piece", "url": "/catalogue/one-piece/",
        "season": sync.LATEST, "lang": "vostfr", "folder": "One Piece (1999) [tmdbid-37854]",
        "start": {"season": "saga 12 elbaf", "episode": 2},
    }]
    monkeypatch.setattr(sync.anime_sama, "website_origin", "https://as.example")
    monkeypatch.setattr(sync.anime_sama, "get_website_url", lambda: None)
    monkeypatch.setattr(sync.proxy, "start_proxy_server", lambda: None)
    loaded = []
    monkeypatch.setattr(
        sync.anime_sama, "get_series",
        lambda url: loaded.append(url) or SimpleNamespace(
            title="One Piece", seasons=_seasons("Saga 12 Elbaf [Episode 1156 à ...]")
        ),
    )
    monkeypatch.setattr(
        sync.anime_sama, "get_season",
        lambda url, resolve_links: SimpleNamespace(
            title="Saga 12 Elbaf", episodes={"vf": [], "vostfr": _episodes(1, 2, 3)}
        ),
    )
    calls = []

    def fake_download(**kwargs):
        calls.append(kwargs)
        return {"done": ["a"], "skipped": [], "failed": [], "moved": ["a"]}

    monkeypatch.setattr(sync, "download_episodes", fake_download)
    scans = []
    monkeypatch.setattr(sync.jellyfin, "refresh_library", lambda: scans.append(1))

    assert sync.run_sync() == 0
    assert loaded == ["https://as.example/catalogue/one-piece/"]
    (call,) = calls
    assert call["first_episode"] == 1156
    assert call["interactive"] is False and call["refresh"] is False
    assert call["library_folder"] == "One Piece (1999) [tmdbid-37854]"
    # Episodes before the start one are left out, numbering untouched.
    assert [e.title for e in call["episodes"]] == ["Épisode 2", "Épisode 3"]
    assert scans == [1]


def test_sync_with_empty_watchlist_does_nothing(monkeypatch):
    monkeypatch.setattr(sync.proxy, "start_proxy_server", pytest.fail)
    assert sync.run_sync() == 0


def test_follow_season_stores_the_library_folder(library, monkeypatch):
    (library / "One Piece (1999) [tmdbid-37854]").mkdir()
    # "Always the latest season", then "From Épisode 18" (index 17).
    answers = iter([1, 17])
    monkeypatch.setattr(anime_sama_handler, "select_from_list", lambda *a, **k: next(answers))
    series = SimpleNamespace(title="One Piece", url="https://as.tv/catalogue/one-piece/")
    access = SeasonAccess("Saga 12 Elbaf [Episode 1156 à ...]", "https://as.tv/x")
    anime_sama_handler.follow_season(series, access, "vostfr", _episodes(*range(1, 27)))
    assert tracker.get_watchlist() == [{
        "provider": "anime-sama", "title": "One Piece", "url": "/catalogue/one-piece/",
        "season": "latest", "lang": "vostfr", "folder": "One Piece (1999) [tmdbid-37854]",
        "start": {"season": "saga 12 elbaf", "episode": 18},
    }]


def test_follow_whole_season(library, monkeypatch):
    answers = iter([0, 0])
    monkeypatch.setattr(anime_sama_handler, "select_from_list", lambda *a, **k: next(answers))
    monkeypatch.setattr(anime_sama_handler, "_library_series_dir", lambda title: None)
    series = SimpleNamespace(title="Jujutsu Kaisen", url="https://as.tv/catalogue/jujutsu-kaisen/")
    access = SeasonAccess("Saison 3", "https://as.tv/x")
    anime_sama_handler.follow_season(series, access, "vostfr", _episodes(1, 2))
    (entry,) = tracker.get_watchlist()
    assert entry["season"] == "Saison 3" and "start" not in entry and "folder" not in entry


def test_sync_skips_a_version_not_out_yet(monkeypatch):
    monkeypatch.setattr(sync.anime_sama, "website_origin", "https://as.example")
    monkeypatch.setattr(sync.anime_sama, "get_series", lambda url: SimpleNamespace(
        title="X", seasons=_seasons("Saison 2")))
    monkeypatch.setattr(sync.anime_sama, "get_season", lambda url, resolve_links: SimpleNamespace(
        title="Saison 2", episodes={"vf": _episodes(1)}))
    monkeypatch.setattr(sync, "download_episodes", pytest.fail)
    result = sync._sync_anime_sama({"url": "/x/", "season": "latest", "lang": "vostfr"})
    assert result["done"] == []
