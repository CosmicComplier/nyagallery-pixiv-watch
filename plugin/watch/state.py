"""Read the gallery index and own the independent, atomic progress checkpoint."""

import fcntl
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

PLUGIN = "pixiv-watch"
STORAGE = Path(__file__).resolve().parents[3]
STATE = STORAGE / ".pixiv-watch"
CHECKPOINT = STATE / "state.json"


def database():
    return sqlite3.connect((STORAGE / "nyagallery-v2.db").resolve().as_uri() + "?mode=ro", uri=True)


def revision():
    with closing(database()) as db:
        row = db.execute(
            "SELECT enabled,config_nonce FROM plugins WHERE id=?", (PLUGIN,)
        ).fetchone()
        if row and row[0] and row[1]:
            return hashlib.sha256(row[1]).hexdigest()


def existing(pid):
    with closing(database()) as db:
        rows = db.execute(
            """SELECT page_index,original_path,file_size,storage_strategy,deletion_status
                            FROM assets WHERE source='pixiv' AND source_id=?""",
            (pid,),
        )
        pages = set()
        for page, path, size, backend, removed in rows:
            if removed:
                pages.add(page or 0)  # A trashed page must stay deleted.
                continue
            if backend and backend != "local":
                pages.add(page or 0)
                continue
            if not path or not path.startswith("original/") or ".." in Path(path).parts:
                continue
            try:
                file = STORAGE / path
                if size and file.stat().st_size == size:
                    pages.add(page or 0)
            except FileNotFoundError:
                continue
        return pages


def save(state):
    tmp = CHECKPOINT.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        json.dump(state, stream, separators=(",", ":"))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, CHECKPOINT)
    fd = os.open(CHECKPOINT.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read_state():
    return json.loads(CHECKPOINT.read_text()) if CHECKPOINT.exists() else {}


def control(action):
    """Coalesce clicks into a single systemd path activation. Never return the queue."""
    rev = revision()
    if not rev:
        raise ValueError("请先保存配置并启用插件")
    STATE.mkdir(mode=0o700, exist_ok=True)
    marker = STATE / "manual"
    with (STATE / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            phase = "running"
        else:
            if action == "update" and not marker.exists():
                tmp = marker.with_suffix(".tmp")
                tmp.write_text(rev, encoding="ascii")
                os.replace(tmp, marker)
            phase = "pending" if marker.exists() else "idle"
        state = read_state()
        if state.get("rev") != rev:
            state = {}
        if phase == "idle" and "queue" in state:
            phase = "retry" if state.get("errors") else "paused"
        if phase == "running" and "queue" in state:
            phase = "listing" if state["index"] >= 0 else "importing"
        fields = (
            "started",
            "finished",
            "next",
            "imported",
            "skipped",
            "failed",
            "masked",
            "pages_read",
        )
        return dict(
            error=state.get("error", ""),
            phase=phase,
            remaining=len(state.get("queue", {})),
            mode=state.get("mode", "full"),
            **{key: state.get(key, 0) for key in fields},
        )
