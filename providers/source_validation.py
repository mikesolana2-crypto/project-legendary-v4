"""Shared validation for source names and HTTPS evidence URLs."""
from __future__ import annotations

from urllib.parse import urlsplit


def valid_https_source(source_name: str, source_url: str) -> bool:
    """Return true only for a named HTTPS source with a real host and no userinfo."""
    if not isinstance(source_name, str) or not source_name.strip():
        return False
    if not isinstance(source_url, str) or not source_url or source_url != source_url.strip():
        return False
    if any(character.isspace() for character in source_url):
        return False
    try:
        parsed = urlsplit(source_url)
        if parsed.scheme != "https" or not parsed.hostname:
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        # Accessing port validates malformed and out-of-range port values.
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            return False
    except ValueError:
        return False
    return True
