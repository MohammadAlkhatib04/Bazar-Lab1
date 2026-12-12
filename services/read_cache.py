"""Bounded read cache and one-process reader/writer barrier.

A backend must acquire begin BEFORE any write, synchronize replicas, then end.
No timeout ever releases a granted writer: uncertain writes fail closed.
"""
from collections import OrderedDict
from contextlib import contextmanager
from copy import deepcopy
from math import isfinite
from threading import Condition
from time import monotonic


class WriteBusy(Exception):
    pass


class ReadCache:
    def __init__(self, enabled=False, capacity=256, ttl=30.0, clock=monotonic):
        if capacity < 1 or not isfinite(ttl) or ttl <= 0:
            raise ValueError("Cache capacity and TTL must be positive")
        self.enabled = enabled
        self.capacity = capacity
        self.ttl = ttl
        self.clock = clock
        self._condition = Condition()
        self._entries = OrderedDict()
        self._readers = 0
        self._writer = None
        self._granted = False
        self._last_completed = None
        self._hits = self._misses = self._invalidations = 0

    @contextmanager
    def read(self):
        # Hold admission across the backend fetch AND response construction.
        with self._condition:
            if self._writer is not None:
                raise WriteBusy("Catalog write in progress")
            self._readers += 1
        try:
            yield
        finally:
            with self._condition:
                self._readers -= 1
                self._condition.notify_all()

    def get(self, key):
        with self._condition:
            entry = self._entries.pop(key, None)
            if self.enabled and entry is not None and entry[0] > self.clock():
                self._entries[key] = entry
                self._hits += 1
                return True, deepcopy(entry[1])
            self._misses += 1
            return False, None

    def put(self, key, data):
        with self._condition:
            # A pending writer has already invalidated; don't refill during drain.
            if not self.enabled or self._writer is not None:
                return
            self._entries[key] = (self.clock() + self.ttl, deepcopy(data))
            self._entries.move_to_end(key)
            while len(self._entries) > self.capacity:
                self._entries.popitem(last=False)

    def begin(self, operation_id, timeout=5.0):
        deadline = monotonic() + timeout
        with self._condition:
            if self._last_completed == operation_id:
                raise WriteBusy("Operation already completed; use a new ID")
            if self._writer not in (None, operation_id):
                raise WriteBusy("Another writer owns the barrier")
            if self._writer is None:
                self._writer = operation_id
                self._entries.clear()
                self._invalidations += 1
            while self._readers:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    # Retain ownership: a lost/late retry must resolve the same ID.
                    raise TimeoutError("Reads did not drain; retry the same operation ID")
                self._condition.wait(remaining)
            if self._writer != operation_id:
                raise WriteBusy("Operation was already released by another callback")
            self._granted = True

    def end(self, operation_id):
        with self._condition:
            if self._writer is None and self._last_completed == operation_id:
                return  # Idempotent ACK after a lost response.
            if self._writer != operation_id or not self._granted:
                raise WriteBusy("Operation does not own a granted barrier")
            self._entries.clear()
            self._last_completed = operation_id
            self._writer = None
            self._granted = False
            self._condition.notify_all()

    def stats(self):
        with self._condition:
            now = self.clock()
            for key in list(self._entries):
                if self._entries[key][0] <= now:
                    del self._entries[key]
            return dict(enabled=self.enabled, entries=len(self._entries),
                        hits=self._hits, misses=self._misses,
                        invalidations=self._invalidations,
                        write_blocked=self._writer is not None,
                        active_reads=self._readers)
