"""Bounded, restartable enumeration and ingestion."""

import sqlite3
import subprocess
import time

from . import gallery, state
from .errors import WatchError, classify
from .pagination import source_complete, start_sweep

PAGE_BUDGET = 30
IMPORT_BUDGET = 12


def enumerate_pages(binary, job):
    for _ in range(PAGE_BUDGET):
        if job["index"] < 0 or state.revision() != job["rev"]:
            return
        page = gallery.read_page(binary, job["index"], job["offset"])
        if state.revision() != job["rev"]:
            return
        job["queue"].update(page["items"])
        job["masked"] += page["masked"]
        job["hours"] = page["hours"]
        job["sources"] = page["sources"]
        if source_complete(job, page):
            job["offset"] = 0
            job["index"] += 1
            if job["index"] == page["sources"]:
                job["index"] = -1
        job.update(errors=0, next=0)
        state.save(job)
        if job["index"] != -1:
            time.sleep(2)


def import_missing(binary, job):
    queue = job["queue"]
    budget = IMPORT_BUDGET
    for pid, expected in list(queue.items()):
        pages = state.existing(pid)
        if all(n in pages for n in range(expected)):
            job["skipped"] += 1
            del queue[pid]
            continue
        if not budget or state.revision() != job["rev"]:
            return
        job["cache"] = True
        state.save(job)
        budget -= 1
        try:
            gallery.sync(binary, pid, pages)
            after = state.existing(pid)
            if not all(n in after for n in range(expected)):
                raise WatchError("artwork")
            job["imported"] += 1
            job["errors"] = 0
        except WatchError as exc:
            if exc.code not in ("artwork", "unavailable", "denied", "gallery"):
                raise
            job["failed"] += 1
            job["error"] = exc.code
            print("Work incomplete", exc.code, flush=True)
        del queue[pid]
        state.save(job)
        time.sleep(2)


def finish(job):
    for key in ("queue", "previous_heads", "overlap", "source_pages"):
        job.pop(key, None)
    now = int(time.time())
    job["finished"] = now
    if job["mode"] == "full" and not job["failed"]:
        job["last_full"] = now
    scheduled = job.pop("scheduled", 0)
    job["next"] = scheduled if scheduled > now else now + job["hours"] * 3600
    if job["failed"]:
        job["next"] = min(job["next"], now + 3600)
    else:
        job.pop("error", None)
    fields = ("mode", "pages_read", "imported", "skipped", "failed", "masked", "next")
    print("Sweep finished", {key: job[key] for key in fields})


def tick(binary, manual=False):
    rev = state.revision()
    if not rev:
        return
    job = state.read_state()
    now = int(time.time())
    if job.get("rev") != rev:
        job = {"rev": rev, "cache": job.get("cache", False)}
    if not manual and now < job.get("next", 0):
        return
    if "queue" not in job:
        job = start_sweep(job, now, manual)
    elif "mode" not in job:
        job.update(mode="full", pages_read=0, previous_heads={}, heads={}, source_pages=0)
    if manual:
        job.update(next=0, errors=0)
    state.save(job)
    try:
        enumerate_pages(binary, job)
        if job["index"] != -1 or state.revision() != rev:
            return
        import_missing(binary, job)
        if state.revision() != rev:
            return
        if job["cache"]:
            gallery.command(binary, "generate-cache", "-workers", "1", timeout=3600)
            job["cache"] = False
        if not job["queue"]:
            finish(job)
        state.save(job)
    except (
        RuntimeError,
        subprocess.TimeoutExpired,
        OSError,
        sqlite3.Error,
        ValueError,
        KeyError,
    ) as exc:
        job["errors"] += 1
        job["error"] = classify(exc)
        delay = min(3600, 300 * 2 ** min(job["errors"] - 1, 4))
        job["next"] = int(time.time()) + delay
        print("Check failed", job["error"], "Retry at", job["next"], flush=True)
        state.save(job)
        raise SystemExit(1) from None
