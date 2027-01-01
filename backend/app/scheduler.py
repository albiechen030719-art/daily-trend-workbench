import asyncio
from contextlib import suppress

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import LOCAL_TZ
from app.fetch import FetchConflict, FetchService
from app.ingest import InboxWatcher


class Scheduler:
    def __init__(self,fetch: FetchService,watcher: InboxWatcher):
        self.fetch=fetch
        self.watcher=watcher
        self.scheduler=AsyncIOScheduler(timezone=LOCAL_TZ)
        self._stopping=False
        self._scan_task: asyncio.Task|None=None

    async def daily(self):
        if self._stopping:
            return
        with suppress(FetchConflict,ValueError):
            request=self.fetch.reserve("scheduled")
            await asyncio.shield(self.fetch.start(request))

    async def scan(self):
        if self._stopping or (self._scan_task and not self._scan_task.done()):
            return
        self._scan_task=asyncio.create_task(asyncio.to_thread(self.watcher.scan,min_age=2))
        try:
            await self._scan_task
        finally:
            self._scan_task=None

    def configure(self):
        prefs=self.fetch.db.preferences()
        if prefs.schedule_enabled:
            hours = "*/2" if prefs.schedule_interval_hours == 2 else prefs.schedule_hour
            self.scheduler.add_job(self.daily,"cron",hour=hours,minute=prefs.schedule_minute,
                               id="daily",replace_existing=True,max_instances=1,coalesce=True,misfire_grace_time=3600)
        elif self.scheduler.get_job("daily"):
            self.scheduler.remove_job("daily")
        self.scheduler.add_job(self.scan,"interval",seconds=prefs.inbox_poll_seconds,
                           id="inbox",replace_existing=True,max_instances=1,coalesce=True)

    def start(self):
        self._stopping=False
        self.configure()
        self.scheduler.start()

    async def stop(self):
        self._stopping=True
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
        if self._scan_task and not self._scan_task.done():
            with suppress(TimeoutError,Exception):
                await asyncio.wait_for(asyncio.shield(self._scan_task),timeout=5)
