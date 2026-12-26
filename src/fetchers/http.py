"""The one place the fetchers touch the network."""

import urllib.request

# France 24 and RFI answer 403 to urllib's default User-Agent.
USER_AGENT = "python-rss-reader/1.0"


def get_bytes(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()
