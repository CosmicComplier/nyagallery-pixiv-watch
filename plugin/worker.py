"""One scheduled batch or a user-requested sweep under the same lock."""

import argparse
import fcntl
import os

from watch import state
from watch.scheduler import tick


def run(binary):
    state.STATE.mkdir(mode=0o700, exist_ok=True)
    with (state.STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        marker = state.STATE / "manual"
        manual = False
        if marker.exists():
            manual = marker.read_text() == state.revision()
            marker.unlink()
        tick(binary, manual=manual)
        while manual:
            checkpoint = state.read_state()
            if "queue" not in checkpoint or checkpoint.get("rev") != state.revision():
                break
            tick(binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary")
    args = parser.parse_args()
    os.umask(0o077)
    run(args.binary)
