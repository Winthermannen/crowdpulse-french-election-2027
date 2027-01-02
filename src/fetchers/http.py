"""The one place the fetchers touch the network."""

import urllib.request

# Some news sites answer 403 to urllib's default User-Agent.
USER_AGENT = "python-rss-reader/1.0"


def get_bytes(url: str, user_agent: str = USER_AGENT) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()
