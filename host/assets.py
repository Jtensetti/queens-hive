"""Fetch bounded same-origin subresources under the tab's active TLS policy."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from time import monotonic
from urllib.parse import urljoin

from transport import fetch, origin

IMAGES = ("image/png", "image/jpeg", "image/gif", "image/webp")


def assets(refs, base, page, mode, cafile, *, media, count, size, jar=None):
    site = origin(page)
    urls = {}
    for key, href in refs:
        try:
            url = urljoin(base, href)
            if origin(url) == site and (url in urls or len(urls) < count):
                urls.setdefault(url, []).append(key)
        except (ValueError, UnicodeError):
            continue
    deadline = monotonic() + 4

    def load(url):
        try:
            return fetch(url, mode, cafile, within=site, deadline=deadline, media_types=media, max_bytes=size, **({"jar":jar} if jar else {})).body
        except (OSError, ValueError, HTTPException):
            return None

    results = {}
    if urls:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for url, data in zip(urls, pool.map(load, urls)):
                if data is not None:
                    for key in urls[url]:
                        results[key] = data
    return results
