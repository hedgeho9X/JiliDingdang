from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from croniter import croniter

from .db import Database
from .schemas import CronJobUpdate


def next_run_from(job: dict, from_time: datetime | None = None) -> str | None:
    base = from_time or datetime.now(UTC)
    schedule_type = job["schedule_type"]
    expr = job["schedule_expr"].strip()
    if schedule_type == "once":
        return expr
    if schedule_type == "interval":
        cleaned = expr.lower().rstrip("m")
        minutes = int(cleaned)
        return (base + timedelta(minutes=minutes)).replace(microsecond=0).isoformat()
    if schedule_type == "cron":
        return croniter(expr, base).get_next(datetime).replace(tzinfo=UTC, microsecond=0).isoformat()
    return None


class CronScheduler:
    def __init__(
        self,
        db: Database,
        poll_seconds: int,
        on_trigger: Callable[[dict, str], Awaitable[dict]],
    ) -> None:
        self.db = db
        self.poll_seconds = poll_seconds
        self.on_trigger = on_trigger
        self._task: asyncio.Task[None] | None = None
        self._running = False

    async def start(self) -> None:
        if self._task is not None:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def _loop(self) -> None:
        while self._running:
            await self.tick()
            await asyncio.sleep(self.poll_seconds)

    async def tick(self) -> None:
        now = datetime.now(UTC).replace(microsecond=0).isoformat()
        for job in self.db.list_due_cron_jobs(now):
            await self.trigger_job(job["id"], "scheduler")

    async def trigger_job(self, job_id: int, source: str) -> dict:
        job = self.db.get_cron_job(job_id)
        if not job:
            raise ValueError(f"Unknown job: {job_id}")
        result = await self.on_trigger(job, source)
        next_run = None if job["schedule_type"] == "once" else next_run_from(job)
        if job["schedule_type"] == "once":
            self.db.update_cron_job(job_id, CronJobUpdate(enabled=False), None)
        self.db.mark_job_run(job_id, next_run)
        run = self.db.add_job_run(
            job_id,
            source,
            "completed",
            str(result.get("output") or ""),
            session_id=result.get("session_id"),
            user_message_id=result.get("user_message_id"),
            assistant_message_id=result.get("assistant_message_id"),
        )
        return run

    @property
    def is_running(self) -> bool:
        return self._running and self._task is not None
