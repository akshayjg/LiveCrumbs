"""Is there a newer LiveCrumbs? Asked once at each start. It only tells the user; nothing is downloaded."""
import re
import urllib.request

VERSION = "1.0.0"               # the release on the downloads page must have the same number: v1.0.0
PAGE = "https://github.com/akshayjg/LiveCrumbs-downloads/releases/latest"


def _parts(version):
    return [int(n) for n in version.split(".")]


def newer():
    """-> the newest version's number, or "" if this is it. GitHub forwards PAGE to .../releases/tag/v<version>."""
    try:
        with urllib.request.urlopen(PAGE, timeout=10) as r:
            latest = re.search(r"/tag/v(\d+(?:\.\d+)*)$", r.url)
    except OSError as e:                        # no internet: never a reason to bother the user
        print(f"Couldn't look for a newer version: {e}")
        return ""
    return latest[1] if latest and _parts(latest[1]) > _parts(VERSION) else ""
