"""Optional periodic Codal check. Off by default."""
from __future__ import annotations

import logging
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from ..database import session_scope
from ..settings_store import SchedulerSettings
from .pipeline import SyncBusy, start_sync

logger = logging.getLogger(__name__)
JOB_ID = "codal-sync"


def _auto_sync() -> None:
    with session_scope() as db:
        try:
            start_sync(db, is_auto=True)
        except SyncBusy:
            logger.info("skipping the scheduled check: another one is running")


class AutoSync:
    def __init__(self) -> None:
        self._scheduler: BackgroundScheduler | None = None

    def start(self, settings: SchedulerSettings) -> None:
        self._scheduler = BackgroundScheduler(timezone="Asia/Tehran")
        self._scheduler.start()
        self.apply(settings)

    def stop(self) -> None:
        if self._scheduler:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None

    def apply(self, settings: SchedulerSettings) -> None:
        if self._scheduler is None:
            return
        if self._scheduler.get_job(JOB_ID):
            self._scheduler.remove_job(JOB_ID)
        if settings.enabled:
            self._scheduler.add_job(
                _auto_sync, "interval", minutes=settings.interval_minutes, id=JOB_ID, max_instances=1, coalesce=True
            )

    def next_run(self) -> datetime | None:
        job = self._scheduler.get_job(JOB_ID) if self._scheduler else None
        return job.next_run_time if job else None


auto_sync = AutoSync()
