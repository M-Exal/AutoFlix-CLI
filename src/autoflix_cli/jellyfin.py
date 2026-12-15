"""Ask Jellyfin to scan its libraries once new episodes are in place.

Optional: set ``jellyfin_url`` and ``jellyfin_api_key`` (Dashboard -> API
Keys) in the settings. Without them, nothing happens and the new files show
up at Jellyfin's next scheduled scan.
"""

import urllib.error
import urllib.request

from .cli_utils import print_info, print_success, print_warning
from .tracker import tracker


def refresh_library(timeout: float = 15) -> bool:
    """Start a scan of every Jellyfin library. True when Jellyfin accepted it."""
    url, key = tracker.get_jellyfin()
    if not (url and key):
        return False
    request = urllib.request.Request(
        f"{url}/Library/Refresh",
        method="POST",
        headers={"Authorization": f'MediaBrowser Token="{key}"'},
    )
    print_info("Asking Jellyfin to scan the library...")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            ok = 200 <= response.status < 300
    except (urllib.error.URLError, OSError) as e:
        print_warning(f"Jellyfin scan not started: {e}")
        return False
    if ok:
        print_success("Jellyfin scan started.")
    else:
        print_warning(f"Jellyfin scan not started (HTTP {response.status}).")
    return ok
