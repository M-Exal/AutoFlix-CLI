# Autoflix 🍿

> Watch movies, series, and anime in **multiple languages** (FR, EN, and more) directly from your terminal.

> 🇫🇷 **Lisez ce README en français : [README.fr.md](README.fr.md)**

**Autoflix** is a CLI inspired by `ani-cli`, always focused on **French content** (VF, VOSTFR) while also supporting other languages like English. It scrapes links from various providers to let you stream content without ads or a browser.

## ✨ Features

- 🇫🇷 **French-first:** Always focused on French content (VF, VOSTFR) as primary target.
- 🌍 **Multi-language support:** Also supports English and other languages.
- 🚀 **Easily extendable:** The architecture allows adding new languages and providers with ease.
- 🎬 **Massive Library:**
  - **French (VF & VOSTFR):** Reliable sources like **Coflix**, **French-Stream**, **Movix**, **Anime‑Sama**, **VoirAnime**, and **FRAnime**.
  - **English & Global:** A huge variety of sources (VidSrc, etc.) providing access to almost any movie or series.
- ⛩️ **Anime:** Latest episodes from dedicated providers.
- 📥 **Episode downloads:** Save one episode or a whole range as `.mp4` (ffmpeg), named for Jellyfin/Plex and optionally moved to your media library.
- 🚫 **No ads, no trackers.**
- ⚡ **Lightweight and fast.**

## 🎥 Demo

https://github.com/user-attachments/assets/99759b2c-b4c1-4565-b1b8-536ba12b5f4d

> [!NOTE]
> The video above shows AutoFlix in action: language selection, provider choice, title search and stream launch.

## 🚀 Installation

### With **uv** (recommended)

```bash
uv tool install autoflix-cli
```

### With **pip**

```bash
pip install autoflix-cli
```

> **Note:** You need an external media player such as **MPV**, **VLC** or **a browser** installed.

## 💻 Usage

```bash
autoflix
```

1. Select your preferred **language**.
2. Select a **provider**.
3. Search for a title.
4. Choose a stream and launch it with your preferred player.

> **Flags are also supported** for non-interactive use:
> `autoflix --search "title"`, `--url`, `--extract`... See [docs/CLI.md](docs/CLI.md).

## 📥 Downloading episodes

Requires **ffmpeg** in your `PATH`. Downloads always go through the local proxy, which adds the headers the hosts require (they answer 403 without them).

1. **⚙ Settings** → **Choose default Player** → **download (ffmpeg)**.
2. Optional: **Download folder** (default `~/Downloads/AutoFlix`) and **Library folder** (e.g. a mounted Samba share such as `/Volumes/medias/Series`, `off` to disable).
3. On **Anime-Sama**, **VoirAnime** or **FRAnime**, pick the first episode, then the last one in **📥 Download up to episode** (pick the same one for a single episode).

The range downloads without any prompt:

- For each episode, every source is tested and the best one is used; if it fails, the next working source is tried.
- An episode that fails does not stop the batch. A summary lists the downloaded, skipped and failed episodes at the end.
- Episodes already in the download folder or the library are skipped, so a range can be safely run again.
- `Ctrl-C` stops the batch and deletes the partial file.
- Batch downloads do not update your watch history or AniList.

**File names.** On Anime-Sama, when the season label gives its range (`Saga 12 Elbaf [Episode 1156 à ...]`), files use absolute numbering: `One Piece - S01E1177.mp4`. If the season lists more episodes than its range announces (recaps listed as episodes), absolute numbers would be wrong, so the site's names are kept with a warning. Otherwise, when the season has a number (`Saison 2`), files go to a season folder: `Saison 02/Jujutsu Kaisen - S02E05.mp4` (an existing `Season 2` folder is reused). Split seasons (`Saison 1 Partie 2`), which restart at episode 1, keep the site's names: `<series> - <season> - <episode>.mp4`.

**Media library.** When a library folder is set, each finished episode is copied (under a `.part` name until complete) into the series folder whose name matches the title, ignoring the year and ids (`One Piece (1999) [tmdbid-37854]`), then removed locally. When it does not exist, the tool offers to create it, with the TMDB id (`Frieren [tmdbid-209867]`, recommended for Jellyfin) or without. If the share is not mounted, several folders match or you decline, the episode stays in the download folder.

**Jellyfin.** With **⚙ Settings** → **Jellyfin scan after downloads** (server URL and API key, Dashboard → API Keys), a library scan starts as soon as a batch added at least one episode.

### 🔔 Following a season (automatic downloads)

With the `download` player, the episode list of an Anime-Sama season offers **🔔 Follow this season**: *this season only*, or *always the latest season* (the most recent numbered season or saga: a new saga is picked up as soon as it is listed), then the episode to start from in this season (so the ones already watched are not fetched). The version (VOSTFR, VF...) and the series folder are remembered. Manage the list in **⚙ Settings** → **🔔 Followed seasons**.

```bash
autoflix --watchlist   # followed seasons
autoflix --sync        # download the new episodes, then exit
```

`--sync` never asks anything: it is meant for a scheduled task (cron...). Episodes already there are skipped, failed ones (not out yet, no source) are tried again on the next run, and Jellyfin is scanned at the end when at least one episode was added. Only one `--sync` runs at a time.

## 🐍 Python API

Autoflix can also be used **as a library**: search providers, resolve content and extract direct streams programmatically. See [docs/API.md](docs/API.md) for the full guide.

```python
import autoflix_cli.api as af

hit = af.search("bofuri", provider="anime-sama")[0]
content = af.get(hit)
season = af.get(content.seasons[0])
stream = af.extract(season.seasons[0].episodes[0].players[0])
```

## 🛠️ Development

```bash
# Clone the repository
git clone https://github.com/PaulExplorer/autoflix-cli.git
cd autoflix-cli

# Install in editable mode
pip install -e .
```

## 📚 Credits

This project uses logic and inspiration from several open-source projects:

- [CineStream (CSX)](https://github.com/SaurabhKaperwan/CSX) by [SaurabhKaperwan](https://github.com/SaurabhKaperwan) - Major inspiration for the multi-provider architecture and English stream extraction.
- [Anime-Sama-Downloader](https://github.com/SertraFurr/Anime-Sama-Downloader) by [SertraFurr](https://github.com/SertraFurr) - Implementation of the `embed4me` stream extraction.
- [cloudstream-extensions-phisher](https://github.com/phisher98/cloudstream-extensions-phisher) by [phisher98](https://github.com/phisher98) - Implementation of the `Veev` stream extraction.
- [Anivexa-API](https://github.com/walterwhite-69/Anivexa-API) by [walterwhite-69](https://github.com/walterwhite-69) - REST API used for English/global anime (VO) stream and subtitle extraction (anizone, anikoto, and more).

## 📜 License

This project is licensed under the GPL-3 License.

## ⚠️ Disclaimer

This notice is to inform you that **Autoflix** functions strictly as an automated search tool and specialized browser. It fetches video file metadata and links from the internet in a manner similar to any standard web browser.

- **No Hosting:** Autoflix does not host, store, or distribute any media files or copyrighted content. All content accessed through this tool is hosted by independent third-party websites.
- **DMCA Compliance:** This software does not violate the provisions of the Digital Millennium Copyright Act (DMCA) as it only provides access to publicly available links and does not store copies of any content on its own servers.
- **User Responsibility:** The use of this software and the legality of streaming content are the sole responsibility of the user, based on their respective country's or state's laws.
- **Copyright Holders:** If you believe any content accessed through this tool violates your intellectual property, please contact the **actual file hosts** or the websites providing the streams, as the developers of this repository have no control over or access to the hosted content.

_This project is for educational purposes only._

## 🤖 Note on AI

This project was developed very quickly with heavy use of AI. The main goal was functionality over code cleanliness or optimization. I apologize for the "spaghetti code", I just wanted it to work!
