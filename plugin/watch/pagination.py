"""Full and incremental scans with independent front-page cursors per source."""

from . import state as storage

FULL_INTERVAL = 7 * 24 * 3600


def start_sweep(state, now, manual):
    # A completed checkpoint without first-page IDs represents a full scan.
    last_full = state.get("last_full", state.get("finished", 0))
    full = not last_full or now - last_full >= FULL_INTERVAL or state.get("failed", 0) > 0
    scheduled = state.get("next", 0) if manual and not state.get("failed") else 0
    return dict(
        rev=state["rev"],
        cache=state.get("cache", False),
        index=0,
        offset=0,
        queue={},
        masked=0,
        imported=0,
        skipped=0,
        failed=0,
        errors=0,
        started=now,
        scheduled=scheduled,
        last_full=last_full,
        mode="full" if full else "recent",
        pages_read=0,
        previous_heads=state.get("heads", {}),
        heads={},
    )


def source_complete(state, page):
    """Scan past the recent window if the previous head has shifted out of it."""
    source = str(state["index"])
    limit = page.get("recent_pages", 2)
    if not limit:
        state["mode"] = "full"
    if not state["offset"]:
        state["heads"][source] = list(page["items"])
        state["source_pages"] = 0
        state["overlap"] = False
    state["pages_read"] += 1
    state["source_pages"] += 1
    state["offset"] += page["count"]
    if state["offset"] >= page["total"]:
        return True
    if state["mode"] == "full":
        return False
    previous = state["previous_heads"].get(source)
    if previous is None:
        # Bootstrap the first-page cursor from local coverage.
        # Only stop at a page of already archived or intentionally removed works.
        if state["source_pages"] < limit or not page["items"]:
            return False
        for pid, expected in page["items"].items():
            pages = storage.existing(pid)
            if not all(n in pages for n in range(expected)):
                return False
        return True
    if set(previous).intersection(page["items"]):
        state["overlap"] = True
    return state["source_pages"] >= limit and state["overlap"]
