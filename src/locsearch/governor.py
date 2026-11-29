"""Request governors: each keeps one service inside its published rate, and stops cold after a block.

loc.gov's rule (loc.gov/apis/json-and-yaml/working-within-limits, read 2026-11-28): the JSON API takes
20 requests a minute, the picture servers 150; over that, a 429 or a CAPTCHA page and a block of one
hour, and the hour starts again with every request made during it. So a governor never asks while
blocked, and it keeps a margin under the published rate.
"""
from __future__ import annotations

import threading
import time
from collections import deque

from locsearch.config import set_setting, setting
from locsearch.log import write_log


class Blocked(Exception):
    """The service blocked us; nothing is sent until `until` (epoch seconds)."""

    def __init__(self, service: str, until: float):
        self.service = service
        self.until = until
        mins = max(1, int((until - time.time() + 59) // 60))
        super().__init__(f"{service} blocked this computer for being too fast. The app sends nothing to it for "
                         f"{mins} more minute{'s' if mins != 1 else ''}; saved searches and items still open.")


class Governor:
    def __init__(self, name: str, per_minute: int, block_setting: str | None = None, block_seconds: int = 3600):
        self.name = name
        self.per_minute = per_minute
        self.block_setting = block_setting
        self.block_seconds = block_seconds
        self._times: deque[float] = deque()
        self._lock = threading.Lock()
        self.waiting = 0            # calls waiting for a turn right now
        self.total = 0              # requests sent since the app opened

    # -- the block ------------------------------------------------------------------------------
    def block_until(self) -> float:
        if not self.block_setting:
            return 0.0
        try:
            return float(setting(self.block_setting) or 0)
        except (TypeError, ValueError):
            return 0.0

    def blocked(self) -> bool:
        return self.block_until() > time.time()

    def block(self, why: str) -> Blocked:
        until = time.time() + self.block_seconds
        if self.block_setting:
            set_setting(self.block_setting, until)
        write_log(f"{self.name}: BLOCKED ({why}); nothing sent until {time.strftime('%I:%M %p', time.localtime(until))}")
        return Blocked(self.name, until)

    def clear_block(self) -> None:
        if self.block_setting:
            set_setting(self.block_setting, 0)

    # -- the rate -------------------------------------------------------------------------------
    def _prune(self, now: float) -> None:
        while self._times and now - self._times[0] >= 60.0:
            self._times.popleft()

    def used(self) -> int:
        with self._lock:
            self._prune(time.time())
            return len(self._times)

    def room(self) -> int:
        return max(0, self.per_minute - self.used())

    def next_free_in(self) -> float:
        with self._lock:
            now = time.time()
            self._prune(now)
            if len(self._times) < self.per_minute:
                return 0.0
            return max(0.0, self._times[0] + 60.0 - now)

    def take(self, wait: bool = True, max_wait: float = 120.0) -> bool:
        """Claim one request. Waits for a free turn (up to max_wait seconds) unless wait is False.
        Raises Blocked while the service has us blocked."""
        start = time.time()
        counted = False
        try:
            while True:
                until = self.block_until()
                if until > time.time():
                    raise Blocked(self.name, until)
                with self._lock:
                    now = time.time()
                    self._prune(now)
                    if len(self._times) < self.per_minute:
                        self._times.append(now)
                        self.total += 1
                        return True
                    free_in = self._times[0] + 60.0 - now
                if not wait or time.time() - start + free_in > max_wait:
                    return False
                if not counted:
                    counted = True
                    with self._lock:
                        self.waiting += 1
                time.sleep(min(0.5, max(0.05, free_in)))
        finally:
            if counted:
                with self._lock:
                    self.waiting -= 1

    def status(self) -> dict:
        until = self.block_until()
        return {
            "name": self.name,
            "used": self.used(),
            "per_minute": self.per_minute,
            "waiting": self.waiting,
            "free_in": round(self.next_free_in(), 1),
            "blocked_until": until if until > time.time() else 0,
            "total": self.total,
        }


# loc.gov publishes 20 a minute for the JSON API and 150 for the picture servers; these keep a margin.
LOC = Governor("loc.gov", 16, "block_until")
IMAGES = Governor("loc.gov pictures", 110, "img_block_until")
# api.data.gov gives a Congress.gov key 5,000 an hour; a block there lasts until the hour turns.
CONGRESS = Governor("Congress.gov", 60, "congress_block_until")
