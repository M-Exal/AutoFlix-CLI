import json
import os
import re
import shutil

from rich.markup import escape
from rich.progress import Progress, SpinnerColumn, TextColumn

from .. import jellyfin
from ..cli_utils import (
    console,
    get_user_input,
    print_divider,
    print_info,
    print_success,
    print_warning,
    select_from_list,
)
from ..player_manager import download_path, play_video
from ..scraping import player, stream_probe
from ..scraping.objects import Player
from ..scraping.player import test_all_scrapers_verbose
from ..tracker import tracker
from .subtitle_prompt import parse_number, parse_season, prompt_extra_subtitles

AUTO_OPTION = "⚡ Auto - test all sources"

# Labels used by the providers for a movie's "season". Compared token by
# token so "Movie", "Film (VF)" and "Film" all match.
_MOVIE_TOKENS = {"movie", "film", "films"}


def _is_movie_label(label: str | None) -> bool:
    tokens = re.findall(r"[a-z]+", str(label or "").lower())
    return any(token in _MOVIE_TOKENS for token in tokens)


def _run_auto_probe(players: list, headers: dict) -> list:
    """Probe every source in parallel, reporting progress as they land."""
    done = 0
    total = len(players)

    def on_done(_source):
        nonlocal done
        done += 1
        progress.update(
            task, description=f"Testing sources... ({done}/{total})"
        )

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task(description="Testing sources...", total=None)
        return stream_probe.probe_sources(players, headers, on_done=on_done)


def _probe_and_report(players: list, headers: dict) -> tuple:
    """Probe every source and report the outcome. Returns (working, dead).

    ``working`` is ranked best first, so ``working[0]`` is the one auto mode
    plays without asking.
    """
    sources = _run_auto_probe(players, headers)
    working = [s for s in sources if s.ok]
    dead = [s for s in sources if not s.ok]

    print_divider()
    if not working:
        print_warning("No source could be resolved.")
    else:
        print_success(
            f"{len(working)}/{len(sources)} source(s) ready, best is "
            f"[cyan]{working[0].menu_label()}[/cyan]"
        )
    for source in dead:
        print_warning(f"{source.embed_name}: {source.error or 'unusable'}")

    return working, dead


def _pick_best_source(players: list, headers: dict, exclude: set = None):
    """Play the best working source without asking (the auto-source setting).

    ``exclude`` holds the sources already tried, so a retry after a failed
    playback moves on to the next one instead of replaying the same dead link.
    """
    exclude = exclude or set()
    working, _ = _probe_and_report(players, headers)
    for source in working:
        if source.embed_url not in exclude:
            return source
    return None


def _select_auto_source(players: list, headers: dict):
    """
    Resolve every source at once and let the user pick a working one.

    Returns the chosen ResolvedSource, or None when the user backs out or no
    source survives the probe (the caller then falls back to the plain list).
    """
    working, dead = _probe_and_report(players, headers)

    # The best source sits at index 0, so Enter alone plays it while the
    # arrow keys still allow an explicit pick.
    options = [s.menu_label() for s in working]
    if dead:
        options.append("")
        options.append(f"── Unreachable ({len(dead)}) ──")
        options.extend(f"── ✗ {s.embed_name} · {s.error or 'unusable'}" for s in dead)
    options.append("← Back to source list")

    choice = select_from_list(options, "⚡ Select source (best quality first):")
    if choice >= len(working):
        return None
    return working[choice]


def _refresh_if_stale(source):
    """Re-extract a link that waited too long in the menu before launching.

    A failed re-extract does not cancel the source: the extraction may have
    hit a transient block while the original link is still alive, and the
    player reports a dead link far better than we can predict one.
    """
    if not source.is_stale:
        return source
    print_info("Link may have expired, resolving it again...")
    refreshed = stream_probe.resolve_source(
        source.embed_name, source.embed_url, source.headers
    )
    if refreshed.ok:
        return refreshed
    print_warning(f"{source.embed_name} is no longer resolvable ({refreshed.error}).")
    return source


def _print_dev_episode_context(
    episode: object,
    selected_player: object,
    headers: dict,
    series_url: str,
    season_url: str,
) -> None:
    """Show episode and embed details before resolving the stream."""
    embed_url = getattr(selected_player, "url", "")
    config, matched = player.match_player_config(embed_url)
    matched = matched or "none"
    print_info(f"[dev] episode URL: {getattr(episode, 'url', '')}")
    print_info(f"[dev] series URL: {series_url}")
    print_info(f"[dev] season URL: {season_url}")
    print_info(f"[dev] embed URL: {embed_url}")
    print_info(f"[dev] headers: {json.dumps(headers or {})}")
    print_info(f"[dev] matched player: {matched}")
    print_info(f"[dev] extractor type: {config.get('type', 'unknown')}")


def _collect_extra_subtitles(
    *,
    ask: bool,
    title: str | None,
    imdb_id: str | None,
    anidb_id: int | None,
    anilist_id: int | None,
    season_title: str,
    episode: object,
    season_number: int | None,
    episode_number: int | None,
    is_movie: bool | None = None,
    year: int | None = None,
    release: str | None = None,
) -> list:
    """Work out the season/episode numbers, then run the subtitle prompt."""
    if not ask:
        return []

    movie = is_movie if is_movie is not None else _is_movie_label(season_title)
    if movie:
        season, episode_no = None, None
    else:
        season = (
            season_number
            if season_number is not None
            else parse_season(season_title)
        )
        if season is None:
            season = 1
        if episode_number is not None:
            episode_no = episode_number
        else:
            episode_no = parse_number(getattr(episode, "title", None))
            # A year or an episode number read from a movie title is not an
            # episode; fall back to the first one only for real series.
            if episode_no is not None and (
                episode_no > 999 or (year and episode_no == year)
            ):
                episode_no = None
        if episode_no is None:
            episode_no = 1

    return prompt_extra_subtitles(
        title=title,
        imdb_id=imdb_id,
        anidb_id=anidb_id,
        anilist_id=anilist_id,
        season=season,
        episode=episode_no,
        is_movie=movie,
        year=year,
        release=release,
    )


def play_episode_flow(
    provider_name: str,
    series_title: str,
    season_title: str,
    episode: object,
    series_url: str,
    season_url: str,
    logo_url: str = None,
    headers: dict = None,
    anilist_callback: callable = None,
    subtitle_title: str = None,
    imdb_id: str = None,
    anidb_id: int = None,
    anilist_id: int = None,
    season_number: int = None,
    episode_number: int = None,
    is_movie: bool | None = None,
    year: int | None = None,
    release: str | None = None,
    ask_subtitles: bool = True,
) -> bool:
    """
    Handle the playback flow for a single episode:
    1. Check for players.
    2. Ask whether to add external subtitles (unless disabled in settings).
    3. Ask user to select a player.
    4. Play the video.
    5. Save progress if successful.
    6. Call optional AniList callback if successful.

    Returns:
        bool: True if playback was successful, False otherwise (back/cancel).
    """

    if not episode.players:
        print_warning("No players found for this episode.")
        return False

    dev_mode = tracker.get_developer_mode()
    supported_players = [p for p in episode.players if player.is_supported(p.url)]
    unsupported_players = [p for p in episode.players if not player.is_supported(p.url)]

    if not supported_players and not (dev_mode and unsupported_players):
        print_warning("No supported players found.")
        return False

    # Default headers if not provided
    if headers is None:
        headers = {}

    # Ask once per episode, before the player loops, so a retry does not ask
    # again. ``subtitle_title`` lets a caller search a cleaner title than the
    # one shown in the window. The user setting disables the prompt entirely
    # (the Golden sources bypass this flow and always ask).
    extra_subtitles = _collect_extra_subtitles(
        ask=ask_subtitles and tracker.get_ask_subtitles(),
        title=subtitle_title or series_title,
        imdb_id=imdb_id,
        anidb_id=anidb_id,
        anilist_id=anilist_id,
        season_title=season_title,
        episode=episode,
        season_number=season_number,
        episode_number=episode_number,
        is_movie=is_movie,
        year=year,
        release=release,
    )

    # Sources already played, so a retry moves on to the next one instead of
    # replaying the same dead link.
    tried_urls: set = set()

    while True:
        resolved_source = None
        selected_player = None

        # Auto-source setting: probe every source and play the best one
        # without ever showing the source menu. Like the "⚡ Auto" entry it
        # needs more than one source to have anything to compare.
        auto_source = tracker.get_auto_source() and len(supported_players) > 1
        if auto_source:
            resolved_source = _pick_best_source(
                supported_players, headers, exclude=tried_urls
            )
            if resolved_source is None:
                print_warning("No working source left, select one manually.")
                auto_source = False
            else:
                print_success(
                    f"Auto-picked: [cyan]{resolved_source.menu_label()}[/cyan]"
                )
                tried_urls.add(resolved_source.embed_url)
                resolved_source = _refresh_if_stale(resolved_source)
                selected_player = Player(
                    name=resolved_source.embed_name,
                    url=resolved_source.embed_url,
                )

        if not auto_source:
            # Player Selection Menu
            player_options = []
            player_map = []  # maps option index -> Player object

            for p in supported_players:
                try:
                    player_options.append(
                        f"{p.name} : {p.url.split('/')[2].split('.')[-2]}"
                    )
                except (IndexError, AttributeError):
                    player_options.append(p.name)
                player_map.append(p)

            # In dev mode, show unsupported players with a clear marker
            if dev_mode and unsupported_players:
                player_options.append("")
                player_options.append("── Unsupported players (dev mode) ──")
                player_map.append(None)  # separator
                player_map.append(None)  # separator header
                for p in unsupported_players:
                    try:
                        domain = p.url.split('/')[2].split('.')[-2]
                    except (IndexError, AttributeError):
                        domain = p.url
                    player_options.append(f"⚠ {p.name} ({domain}) [NOT SUPPORTED]")
                    player_map.append(p)

            player_options.append("← Back")

            # Auto only makes sense with something to compare against.
            auto_index = None
            if len(supported_players) > 1:
                auto_index = 0
                player_options.insert(0, AUTO_OPTION)
                player_map.insert(0, AUTO_OPTION)

            player_idx = select_from_list(
                player_options,
                "🎮 Select Player:",
            )

            if player_idx == len(player_options) - 1:  # Back selected
                return False

            selected_player = player_map[player_idx]

            # --- Auto mode: test every source, then pick a working one ---
            if auto_index is not None and player_idx == auto_index:
                resolved_source = _select_auto_source(supported_players, headers)
                if resolved_source is None:
                    continue  # back to the source list
                resolved_source = _refresh_if_stale(resolved_source)
                if not resolved_source.ok:
                    continue
                selected_player = Player(
                    name=resolved_source.embed_name, url=resolved_source.embed_url
                )

        # Skip separator lines (user shouldn't land here, but guard anyway)
        if selected_player is None:
            continue

        # --- Dev mode: test unsupported players with all scrapers ---
        # Auto mode only ever picks supported sources, so the scraper sweep
        # (which exists to find a parser for an unknown embed) never applies.
        if resolved_source is None and not player.is_supported(selected_player.url):
            print_info(f"Testing {selected_player.name} with all available scrapers...")
            verbose_results = test_all_scrapers_verbose(selected_player.url, headers)
            for name, res in verbose_results.items():
                if res["ok"]:
                    print_success(f"{name} [{res['elapsed']:.1f}s] -> {res['stream_url']}")
                else:
                    print_info(f"{name} [{res['elapsed']:.1f}s] failed: {res['error']}")
            scraper_results = {
                n: r["stream_url"] for n, r in verbose_results.items() if r["ok"]
            }

            if scraper_results:
                scraper_names = list(scraper_results.keys())
                print_success(f"Found {len(scraper_names)} working scraper(s): {', '.join(scraper_names)}")
                scraper_opts = [f"{name} -> {scraper_results[name]}" for name in scraper_names]
                scraper_opts.append("← Back to player selection")
                scraper_idx = select_from_list(scraper_opts, "Select scraper to use:")

                if scraper_idx == len(scraper_names):
                    continue  # back to player list

                chosen_name = scraper_names[scraper_idx]
                stream_url = scraper_results[chosen_name]
                print_info(f"Using scraper '{chosen_name}' -> {stream_url}")

                # Create a fake player with the resolved stream URL
                selected_player = Player(name=f"{selected_player.name} [dev:{chosen_name}]", url=stream_url)
            else:
                print_warning("No scraper could extract a stream from this player.")
                print_info("This player is not supported and no existing scraper works with it.")
                continue

        # Construct title for player window
        window_title = f"{series_title} - {season_title} - {episode.title}"

        if dev_mode:
            _print_dev_episode_context(
                episode, selected_player, headers, series_url, season_url
            )

        success = play_video(
            selected_player.url,
            # A pre-resolved source carries the headers it was extracted with,
            # which are not always the episode-wide ones.
            headers=resolved_source.headers if resolved_source else headers,
            title=window_title,
            subtitles=extra_subtitles,
            resolved=resolved_source,
        )

        if success:
            # Save Local Progress

            tracker.save_progress(
                provider=provider_name,
                series_title=series_title,
                season_title=season_title,
                episode_title=episode.title,
                series_url=series_url,
                season_url=season_url,
                episode_url=episode.url if hasattr(episode, "url") else "",
                logo_url=logo_url,
            )

            # AniList Hook
            if anilist_callback:
                anilist_callback()

            return True
        else:
            # Playback failed
            retry = select_from_list(
                ["Try another server/player", "← Back to main menu"],
                "What would you like to do?",
            )
            if retry == 1:  # Back
                return False
            # Loop continues to select list


def ask_download_range(episodes: list, start_idx: int):
    """Ask the last episode of a batch download. None when backing out."""
    options = [e.title for e in episodes[start_idx:]] + ["← Back"]
    choice = select_from_list(options, "📥 Download up to episode:")
    if choice == len(options) - 1:
        return None
    return episodes[start_idx : start_idx + choice + 1]


def absolute_episode_start(season_label: str, episode_count: int):
    """First absolute episode number of a season, read from its label.

    ``"Saga 12 Elbaf [Episode 1156 à ...]"`` gives 1156. None when the label
    holds no range, or when the season lists more episodes than its range
    announces: recaps listed as plain episodes would shift every number.
    """
    match = re.search(r"\[Episode (\d+)\s+\S+\s+(\d+|\.\.\.)\]", season_label or "")
    if not match:
        return None
    start = int(match[1])
    if match[2] != "..." and episode_count > int(match[2]) - start + 1:
        print_warning(
            f"{episode_count} episodes listed for the range {start}-{match[2]}: "
            "absolute numbers would be wrong, keeping the site's episode names."
        )
        return None
    return start


# "One Piece (1999) [tmdbid-37854]" -> "One Piece"
_LIBRARY_NAME_EXTRAS = re.compile(r"\(\d{4}\)|\[[^\]]*\]")
# Season folders Jellyfin understands: "Saison 01", "Season 2"...
_SEASON_DIR = re.compile(r"^(?:saison|season)\s*0*(\d+)$", re.IGNORECASE)
# Split seasons ("Saison 1 Partie 2") restart their numbering: SxxEyy names
# would collide with the first part.
_SPLIT_SEASON = re.compile(r"\b(?:partie|part|cour)\b", re.IGNORECASE)
_FOLDER_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def episode_naming(
    series_title: str,
    season_title: str,
    episode_title: str,
    first_episode: int = None,
    season_number: int = None,
) -> tuple[str, str]:
    """``(season folder, file title)`` of an episode, as Jellyfin expects.

    - absolute numbering (``first_episode``, One Piece on Anime-Sama):
      ``("", "One Piece - S01E1173")``, at the root of the series folder;
    - a season number (given, or read from ``"Saison 2"``):
      ``("Saison 02", "Jujutsu Kaisen - S02E05")``;
    - otherwise the site's names, ``("", "<series> - <season> - <episode>")``.
    """
    number = parse_number(episode_title)
    if first_episode and number:
        return "", f"{series_title} - S01E{first_episode + number - 1:02d}"
    if season_number is None and not _SPLIT_SEASON.search(season_title or ""):
        season_number = parse_season(season_title)
    if season_number is not None and number:
        return (
            f"Saison {season_number:02d}",
            f"{series_title} - S{season_number:02d}E{number:02d}",
        )
    return "", f"{series_title} - {season_title} - {episode_title}"


def _season_dir(series_dir: str, folder: str) -> str:
    """Where a season's episodes go: an existing ``Season 2``/``Saison 02``
    folder of that number when there is one, else ``folder``."""
    match = _SEASON_DIR.match(folder or "")
    if not match:
        return os.path.join(series_dir, folder) if folder else series_dir
    if os.path.isdir(series_dir):
        for name in sorted(os.listdir(series_dir)):
            found = _SEASON_DIR.match(name)
            if (
                found
                and int(found[1]) == int(match[1])
                and os.path.isdir(os.path.join(series_dir, name))
            ):
                return os.path.join(series_dir, name)
    return os.path.join(series_dir, folder)


def _ask_create_series_dir(root: str, series_title: str):
    """Offer to create the series folder. Its path, or None to keep the
    episodes in the download folder."""
    name = _FOLDER_UNSAFE.sub("", series_title).strip(" .")
    choice = select_from_list(
        [
            f"Create '{name} [tmdbid-…]' (TMDB id, recommended)",
            f"Create '{name}'",
            "Keep the episodes in the download folder",
        ],
        f"No folder for '{series_title.strip()}' in the library:",
    )
    if choice == 2 or not name:
        return None
    if choice == 0:
        tmdb_id = get_user_input(
            "TMDB id (the number in themoviedb.org/tv/<id>, empty = none)"
        )
        if tmdb_id is None:
            return None
        if tmdb_id.strip().isdigit():
            name = f"{name} [tmdbid-{tmdb_id.strip()}]"
    path = os.path.join(root, name)
    try:
        os.makedirs(path, exist_ok=True)
    except OSError as e:
        print_warning(f"Could not create {escape(path)}: {e}")
        return None
    print_success(f"Created {escape(path)}")
    return path


def _library_series_dir(
    series_title: str, folder: str = None, interactive: bool = True
):
    """Folder of the series in the media library, or None.

    ``folder`` names it directly (followed seasons store it), and is created
    when missing. Otherwise the one folder whose name, without year and
    ``[ids]``, is the series title; when there is none, the user may create
    it (``interactive``). An unmounted share simply does not exist.
    """
    root = tracker.get_library_dir()
    if not root:
        return None
    root = os.path.expanduser(root)
    if not os.path.isdir(root):
        print_warning(
            f"Library folder not reachable (share not mounted?): {escape(root)}. "
            "Episodes stay in the download folder."
        )
        return None

    if folder:
        path = os.path.join(root, folder)
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as e:
            print_warning(f"Could not create {escape(path)}: {e}")
            return None
        print_info(f"Library folder: [cyan]{escape(path)}[/cyan]")
        return path

    wanted = series_title.strip().casefold()
    matches = [
        name
        for name in sorted(os.listdir(root))
        if os.path.isdir(os.path.join(root, name))
        and _LIBRARY_NAME_EXTRAS.sub("", name).strip().casefold() == wanted
    ]
    if not matches and interactive:
        return _ask_create_series_dir(root, series_title)
    if len(matches) != 1:
        print_warning(
            f"{'Several folders' if matches else 'No folder'} for "
            f"'{escape(series_title.strip())}' in {escape(root)}: episodes stay "
            "in the download folder."
        )
        return None
    print_info(f"Library folder: [cyan]{escape(os.path.join(root, matches[0]))}[/cyan]")
    return os.path.join(root, matches[0])


def _move_to_library(path: str, dest_dir: str) -> bool:
    """Move a finished download into ``dest_dir`` (created when missing).

    Copied under a ``.part`` name first, so the media server never picks up
    a half-copied file, then renamed and the local copy removed.
    """
    dest = os.path.join(dest_dir, os.path.basename(path))
    part = dest + ".part"
    print_info("Copying to the library...")
    moved = False
    try:
        os.makedirs(dest_dir, exist_ok=True)
        shutil.copyfile(path, part)
        os.replace(part, dest)
        moved = True
    except OSError as e:
        print_warning(f"Could not copy to the library ({e}), kept in {escape(path)}.")
    finally:
        if not moved:
            try:
                os.remove(part)
            except OSError:
                pass
    if moved:
        os.remove(path)
        print_success(f"In the library: {escape(dest)}")
    return moved


def download_episodes(
    series_title: str,
    season_title: str,
    episodes: list,
    resolve_players: callable,
    headers: dict,
    first_episode: int = None,
    season_number: int = None,
    library_folder: str = None,
    interactive: bool = True,
    refresh: bool = True,
) -> dict:
    """Download a range of episodes without asking anything.

    Each episode is resolved, its sources probed, then the best one handed
    to the "download" player; on failure the next working source is tried.
    A failed episode never stops the batch. ``resolve_players(episode)``
    returns the episode's embed players (provider specific).

    Files are named as in :func:`episode_naming`. Finished files are moved
    to the library folder when one is set (season subfolder included), then
    Jellyfin is asked to scan (``refresh``, when configured).
    ``interactive=False`` never asks anything (``autoflix --sync``).

    Returns the episode titles ``{"done", "skipped", "failed", "moved"}``.
    """
    done, skipped, failed, moved = [], [], [], []
    library = _library_series_dir(
        series_title, folder=library_folder, interactive=interactive
    )

    for index, episode in enumerate(episodes, 1):
        print_divider()
        print_info(f"[{index}/{len(episodes)}] [cyan]{escape(episode.title)}[/cyan]")
        subdir, title = episode_naming(
            series_title, season_title, episode.title, first_episode, season_number
        )

        target = download_path(title)
        dest_dir = library and _season_dir(library, subdir)
        in_library = dest_dir and os.path.join(dest_dir, os.path.basename(target))
        existing = next(
            (p for p in (target, in_library) if p and os.path.exists(p)), None
        )
        if existing:
            print_warning(f"Already downloaded, skipping: {escape(existing)}")
            skipped.append(episode.title)
            continue

        try:
            if not episode.players:
                episode.players = resolve_players(episode) or []
            supported = [p for p in episode.players if player.is_supported(p.url)]
            working, _ = _probe_and_report(supported, headers) if supported else ([], [])

            ok = False
            for source in working:
                source = _refresh_if_stale(source)
                if not source.ok:
                    continue
                if play_video(
                    source.embed_url,
                    headers=source.headers,
                    title=title,
                    resolved=source,
                    player_code="download",
                ):
                    ok = True
                    break
                print_warning("Trying the next source...")
        except Exception as e:
            print_warning(f"Error on {escape(episode.title)}: {e}")
            ok = False

        if ok and dest_dir and _move_to_library(target, dest_dir):
            moved.append(episode.title)
        (done if ok else failed).append(episode.title)

    print_divider()
    print_success(f"Downloaded: {len(done)}")
    if skipped:
        print_warning(f"Skipped (already there): {len(skipped)}")
    if failed:
        print_warning(f"Failed: {len(failed)} ({escape(', '.join(failed))})")
    if moved and refresh:
        jellyfin.refresh_library()
    return {"done": done, "skipped": skipped, "failed": failed, "moved": moved}
