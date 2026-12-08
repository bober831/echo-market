import hashlib
import logging
from abc import ABC, abstractmethod
import os
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)


class Source(ABC):
    @abstractmethod
    async def fetch(self):
        raise NotImplementedError


class JsonFeedSource(Source):
    def __init__(self):
        self.urls = [x.strip() for x in os.getenv("FEED_URLS", "").split(",") if x.strip()]
        self.source_keys = []
        for url in self.urls:
            parsed = urlparse(url)
            if parsed.scheme == "https":
                self.source_keys.append(parsed.netloc)
        self.last_successful_sources = []

    async def fetch(self):
        found = []
        self.last_successful_sources = []
        timeout = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "20"))
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            for url in self.urls:
                parsed = urlparse(url)
                if parsed.scheme != "https":
                    log.warning("Skipping non-HTTPS feed: %s", parsed.netloc)
                    continue
                source_key = parsed.netloc + parsed.path
                try:
                    response = await client.get(url, headers={"Accept": "application/json"})
                    response.raise_for_status()
                    payload = response.json()
                    items = payload if isinstance(payload, list) else payload.get("items", [])
                    if not isinstance(items, list):
                        raise ValueError("JSON feed must be an array or contain an items array")
                    self.last_successful_sources.append(source_key)
                    for raw in items:
                        if not isinstance(raw, dict):
                            continue
                        item = dict(raw)
                        stable = item.get("id") or item.get("url") or hashlib.sha256(
                            repr(sorted(item.items())).encode()
                        ).hexdigest()
                        item["_source"] = parsed.netloc
                        item["_source_key"] = source_key
                        item["_key"] = source_key + ":" + str(stable)
                        found.append(item)
                except Exception:
                    log.exception("Feed failed: %s", parsed.netloc)
        self.last_successful_sources = list(dict.fromkeys(self.last_successful_sources))
        return found
