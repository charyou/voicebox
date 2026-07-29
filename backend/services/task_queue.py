"""
Serial generation queue — ensures only one TTS inference runs at a time
to avoid GPU contention.
"""

import asyncio
import logging
import time
from collections.abc import Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal

logger = logging.getLogger(__name__)

# Keep references to fire-and-forget background tasks to prevent GC
_background_tasks: set = set()


@dataclass
class GenerationJob:
    """Queued generation work plus the generation ID it belongs to."""

    generation_id: str
    coro: Coroutine
    enqueued_at: float


# Generation queue — serializes TTS inference to avoid GPU contention
_generation_queue: asyncio.Queue = None  # type: ignore  # initialized at startup
_generation_worker_task: asyncio.Task | None = None
_generation_lock: asyncio.Lock | None = None
_queued_generation_ids: set[str] = set()
_running_generation_tasks: dict[str, asyncio.Task] = {}
_cancelled_generation_ids: set[str] = set()


def create_background_task(coro) -> asyncio.Task:
    """Create a background task and prevent it from being garbage collected."""
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task


async def _generation_worker():
    """Worker that processes generation tasks one at a time."""
    while True:
        job = await _generation_queue.get()
        try:
            async with generation_slot(job.generation_id, enqueued_at=job.enqueued_at):
                if job.generation_id in _cancelled_generation_ids:
                    _cancelled_generation_ids.discard(job.generation_id)
                    job.coro.close()
                    continue

                task = asyncio.create_task(job.coro)
                _running_generation_tasks[job.generation_id] = task
                _queued_generation_ids.discard(job.generation_id)
                try:
                    await task
                except asyncio.CancelledError:
                    if not task.cancelled():
                        raise
        except Exception:
            logger.exception("Generation worker failed for %s", job.generation_id)
            await _force_fail_if_active(
                job.generation_id,
                "Worker exited without writing terminal status",
            )
        finally:
            _running_generation_tasks.pop(job.generation_id, None)
            _queued_generation_ids.discard(job.generation_id)
            _generation_queue.task_done()


async def _force_fail_if_active(generation_id: str, error: str) -> None:
    """Best-effort recovery — flip an active row to failed if the worker
    bailed before writing a terminal status. Catches the case where the gen
    coroutine's own status-write raised (e.g. SQLite lock contention)."""
    try:
        from ..database import Generation as DBGeneration, get_db
        from . import history

        db = next(get_db())
        try:
            gen = db.query(DBGeneration).filter_by(id=generation_id).first()
            if gen is None:
                return
            if (gen.status or "completed") not in ("loading_model", "generating"):
                return
            await history.update_generation_status(
                generation_id=generation_id,
                status="failed",
                db=db,
                error=error,
            )
        finally:
            db.close()
    except Exception:
        logger.exception("Could not mark generation %s as failed", generation_id)


@asynccontextmanager
async def generation_slot(label: str, *, enqueued_at: float | None = None):
    """Reserve the single TTS inference slot.

    Queue-backed generations and direct-response HTTP generations share this
    lock so two model calls cannot contend for GPU memory. The wait time is
    logged separately from inference time to make API latency diagnosable.
    """
    if _generation_lock is None:
        raise RuntimeError("Generation queue has not been initialized")

    wait_started = enqueued_at if enqueued_at is not None else time.monotonic()
    async with _generation_lock:
        queue_wait = time.monotonic() - wait_started
        logger.info("TTS slot acquired: label=%s queue_wait_s=%.3f", label, queue_wait)
        yield


def enqueue_generation(generation_id: str, coro):
    """Add a generation coroutine to the serial queue."""
    if _generation_queue is None:
        raise RuntimeError("Generation queue has not been initialized")

    _queued_generation_ids.add(generation_id)
    _generation_queue.put_nowait(
        GenerationJob(
            generation_id=generation_id,
            coro=coro,
            enqueued_at=time.monotonic(),
        )
    )


def cancel_generation(generation_id: str) -> Literal["queued", "running"] | None:
    """Cancel a queued or running generation if it is still active."""
    running_task = _running_generation_tasks.get(generation_id)
    if running_task is not None:
        running_task.cancel()
        return "running"

    if generation_id in _queued_generation_ids:
        _queued_generation_ids.discard(generation_id)
        _cancelled_generation_ids.add(generation_id)
        return "queued"

    return None


def init_queue(force: bool = False):
    """Initialize the generation queue and start the worker.

    Must be called once during application startup (inside a running event loop).
    """
    global _generation_queue, _generation_worker_task, _generation_lock
    global _queued_generation_ids, _running_generation_tasks, _cancelled_generation_ids

    if _generation_worker_task is not None and not _generation_worker_task.done():
        if not force:
            return
        _generation_worker_task.cancel()
        for task in list(_running_generation_tasks.values()):
            task.cancel()

    _generation_queue = asyncio.Queue()
    _generation_lock = asyncio.Lock()
    _queued_generation_ids = set()
    _running_generation_tasks = {}
    _cancelled_generation_ids = set()
    _generation_worker_task = create_background_task(_generation_worker())
