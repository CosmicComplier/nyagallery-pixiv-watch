"""Install as the gallery account. Only system unit operations use sudo."""

import argparse
import fcntl
import json
import os
import pwd
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
UNITS = ("pixiv-watch.service", "pixiv-watch.path", "pixiv-watch.timer")
SYSTEM = Path("/etc/systemd/system")
TRIGGERS = UNITS[1:]


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def locate_binary(root, explicit):
    if explicit:
        binary = (root / explicit).resolve()
    else:
        candidates = [
            f for f in (root / "nyagallery", *root.glob("nyagallery-*/nyagallery")) if f.is_file()
        ]
        require(len(candidates) == 1, "Pass --binary with the path to the gallery executable")
        binary = candidates[0].resolve()
    require(binary.is_file() and os.access(binary, os.X_OK), "Gallery binary is not executable")
    return binary


def preflight(root, binary):
    for name in (
        "config.yaml",
        "sdk/python/nyagallery_sdk/runner.py",
        "plugins/pixiv-scraper/main.py",
        "storage/nyagallery-v2.db",
    ):
        require((root / name).is_file(), f"Expected {name} under {root}")
    require(shutil.which("ffmpeg"), "Install ffmpeg in PATH")
    uri = (root / "storage/nyagallery-v2.db").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("SELECT id,enabled,config_nonce FROM plugins LIMIT 0")
        db.execute(
            "SELECT source,source_id,page_index,original_path,file_size,storage_strategy,deletion_status FROM assets LIMIT 0"
        )
    for action in ("check", "test"):
        subprocess.run([binary, "plugin", action, PROJECT / "plugin"], cwd=root, check=True)


def render(root, binary, dest):
    values = dict(
        ROOT=str(root),
        USER=pwd.getpwuid(os.getuid()).pw_name,
        PYTHON=sys.executable,
        BINARY=str(binary),
    )
    require(
        all(re.fullmatch(r"[A-Za-z0-9_./+-]+", v) for v in values.values()),
        "Systemd templates require simple paths and account names",
    )
    dest.mkdir()
    for unit in UNITS:
        text = (PROJECT / "deploy/systemd" / (unit + ".in")).read_text()
        for key, value in values.items():
            text = text.replace("@" + key + "@", value)
        (dest / unit).write_text(text)


def privileged(*args):
    subprocess.run(["sudo", "--", *args], check=True)


def install_units(folder):
    for name in UNITS:
        src = folder / name
        target = SYSTEM / name
        if src.exists():
            privileged("install", "-o", "root", "-g", "root", "-m", "0644", src, target)
        elif target.is_file():
            privileged("unlink", target)
    privileged("systemctl", "daemon-reload")
    for name in TRIGGERS:
        if (folder / name).is_file():
            privileged("systemctl", "enable", "--now", name)


def prepare_panel(root, url, temp, replace):
    panel = root / "web/out"
    if panel.exists():
        marker = panel / ".pixiv-watch"
        require(
            marker.exists() or replace,
            "Existing custom frontend detected. Use --replace-panel to back it up and replace it.",
        )
    subprocess.run([sys.executable, PROJECT / "integrations/build_panel.py", url, temp], check=True)
    (temp / ".pixiv-watch").touch()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "install", "uninstall", "rollback"])
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--panel", metavar="GALLERY_URL")
    parser.add_argument("--replace-panel", action="store_true")
    parser.add_argument("--backup", help="Snapshot name printed during installation")
    parser.add_argument(
        "--files-only", action="store_true", help="Leave systemd configuration to the operator"
    )
    args = parser.parse_args()
    require(sys.version_info >= (3, 11), "Use Python 3.11+")
    require(os.getuid() != 0, "Run as the gallery service account, not root")
    os.umask(0o077)
    root = args.root.resolve(strict=True)
    storage = root / "storage"
    target = storage / "plugins/pixiv-watch"
    panel = root / "web/out"
    state = storage / ".pixiv-watch"
    snapshots = root / ".pixiv-watch-backups"
    require(storage.is_dir() and (root / "config.yaml").is_file(), "Invalid gallery directory")
    require(
        all(
            not path.is_symlink()
            for path in (storage, target.parent, target, state, snapshots, panel.parent, panel)
        ),
        "Storage, plugin and frontend destinations must be real directories",
    )
    if target.exists():
        require(
            json.loads((target / "plugin.json").read_text())["id"] == "pixiv-watch",
            "Target is not a Pixiv Watch installation",
        )
    if args.action in ("check", "install"):
        binary = locate_binary(root, args.binary)
        preflight(root, binary)
        if args.action == "check":
            return
    if args.action == "rollback":
        require(
            args.backup and re.fullmatch(r"snapshot-[a-z0-9_]+", args.backup),
            "Specify --backup snapshot-NAME",
        )
        old = snapshots / args.backup
        meta = json.loads((old / "snapshot.json").read_text())
        require(
            meta["files_only"] == args.files_only,
            "Use the same --files-only setting as the snapshot",
        )
        change_panel = meta["panel"]
    elif args.action == "install":
        change_panel = bool(args.panel)
    else:
        require(target.is_dir(), "Plugin is not installed")
        change_panel = (panel / ".pixiv-watch").exists()

    state.mkdir(mode=0o700, exist_ok=True)
    snapshots.mkdir(mode=0o700, exist_ok=True)
    target.parent.mkdir(exist_ok=True)
    if change_panel:
        panel.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=snapshots) as tmpdir:
        tmp = Path(tmpdir)
        if args.action == "install":
            shutil.copytree(
                PROJECT / "plugin",
                tmp / "plugin",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            render(root, binary, tmp / "units")
            if change_panel:
                prepare_panel(root, args.panel, tmp / "panel", args.replace_panel)
        elif args.action == "rollback":
            for part in ("plugin", "panel", "units"):
                if (old / part).is_dir():
                    shutil.copytree(old / part, tmp / part)
        if not args.files_only:
            require(
                shutil.which("sudo") and shutil.which("systemctl"),
                "Install sudo and systemd or use --files-only",
            )
            subprocess.run(["sudo", "-v"], check=True)
        with (state / "lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit("A sweep is active. Retry after it finishes.") from None
            require(not (state / "manual").exists(), "A manual update is pending")
            backup = Path(tempfile.mkdtemp(prefix="snapshot-", dir=snapshots))
            print("Snapshot:", backup.name, flush=True)
            if (state / "state.json").is_file():
                shutil.copy2(state / "state.json", backup / "state.json")
            (backup / "units").mkdir()
            if not args.files_only:
                for name in UNITS:
                    path = SYSTEM / name
                    require(not path.is_symlink(), "Refusing to replace a symlinked system unit")
                    if path.is_file():
                        require(
                            target.exists() or args.action == "rollback",
                            "Existing system units conflict",
                        )
                        shutil.copy2(path, backup / "units" / name)
                if any((SYSTEM / name).is_file() for name in TRIGGERS):
                    privileged(
                        "systemctl",
                        "disable",
                        "--now",
                        *[n for n in TRIGGERS if (SYSTEM / n).is_file()],
                    )
            destinations = {"plugin": target}
            if change_panel:
                destinations["panel"] = panel
            changed = []
            try:
                for key, dest in destinations.items():
                    if dest.exists():
                        dest.rename(backup / key)
                    changed.append(key)
                    if (tmp / key).exists():
                        (tmp / key).rename(dest)
                if not args.files_only:
                    install_units(tmp / "units")
                (backup / "snapshot.json").write_text(
                    json.dumps(dict(panel=change_panel, files_only=args.files_only))
                )
            except BaseException:
                for key in reversed(changed):
                    dest = destinations[key]
                    if dest.exists():
                        dest.rename(tmp / key)
                    if (backup / key).exists():
                        (backup / key).rename(dest)
                if not args.files_only:
                    install_units(backup / "units")
                raise
            if args.files_only and (tmp / "units").exists():
                (tmp / "units").rename(backup / "rendered")
            print("Done. Rescan plugins in the admin panel and reload the page.")


if __name__ == "__main__":
    main()
