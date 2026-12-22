"""Two background threads: one for Codal checks, one for sending, so neither blocks the other."""
from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from typing import Any

from ..config import config

logger = logging.getLogger(__name__)


class Worker:
    """Runs submitted functions one after another."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._queue: queue.Queue[tuple[Callable[..., Any], tuple[Any, ...]] | None] = queue.Queue()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None and not config.jobs_inline:
            self._thread = threading.Thread(target=self._loop, name=self._name, daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 5) -> None:
        if self._thread:
            self._queue.put(None)
            self._thread.join(timeout)
            self._thread = None

    def submit(self, function: Callable[..., Any], *args: Any) -> None:
        if config.jobs_inline:
            self._run(function, args)
        else:
            self._queue.put((function, args))

    def _loop(self) -> None:
        while (job := self._queue.get()) is not None:
            self._run(*job)

    def _run(self, function: Callable[..., Any], args: tuple[Any, ...]) -> None:
        try:
            function(*args)
        except Exception:
            logger.exception("job %s failed", getattr(function, "__name__", function))


sync_worker = Worker("codal-sync")
send_worker = Worker("sms-send")
