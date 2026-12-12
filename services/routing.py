"""Independent round-robin pools; misses advance catalog, sales advance order."""
from threading import Lock
from urllib.parse import urlsplit


class RoundRobin:
    def __init__(self, urls):
        self.urls = tuple(url.strip().rstrip("/") for url in urls if url.strip())
        if not self.urls or len(set(self.urls)) != len(self.urls):
            raise ValueError("Backend URLs must be nonempty and distinct")
        for url in self.urls:
            parsed = urlsplit(url)
            if (parsed.scheme not in ("http", "https") or not parsed.hostname
                    or parsed.username or parsed.password or parsed.query
                    or parsed.fragment or parsed.path):
                raise ValueError("Backend URLs must be HTTP(S) origins")
            parsed.port  # Validate malformed ports at startup.
        self._index = 0
        self._lock = Lock()

    def next(self):
        with self._lock:
            url = self.urls[self._index]
            self._index = (self._index + 1) % len(self.urls)
            return url
