"""Invoke the official CLI without passing Pixiv credentials on the command line."""

import json
import os
import subprocess

from .errors import WatchError, classify
from .state import PLUGIN


def command(binary, *args, env=None, timeout=120):
    proc = subprocess.run(
        [binary, *args],
        env={**os.environ, **(env or {})},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
    )
    if proc.returncode:
        raise WatchError(classify(proc.stderr, "gallery"))
    return proc.stdout


def read_page(binary, index, offset):
    data = command(
        binary,
        "plugin",
        "run",
        "-plugin",
        PLUGIN,
        "-action",
        "service",
        "-capability",
        "service:pixiv-watch",
        "-input",
        json.dumps(dict(index=index, offset=offset)),
        env={"PIXIV_WATCH_JOB": "1"},
    )
    return json.loads(data)["result"]


def sync(binary, pid, pages):
    command(
        binary,
        "plugin",
        "sync",
        "-plugin",
        PLUGIN,
        "-visibility",
        "private",
        "-duplicate-policy",
        "skip",
        "-target",
        "pixiv:" + pid,
        env={"PIXIV_WATCH_PID": pid, "PIXIV_WATCH_SKIP": ",".join(map(str, sorted(pages)))},
        timeout=1800,
    )
