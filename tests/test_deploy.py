"""Exercise install, upgrade, rollback and removal in an isolated gallery layout."""

import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from deploy import manage


class InstallerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in (
            "config.yaml",
            "sdk/python/nyagallery_sdk/runner.py",
            "plugins/pixiv-scraper/main.py",
            "storage/nyagallery-v2.db",
        ):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        with closing(sqlite3.connect(self.root / "storage/nyagallery-v2.db")) as con:
            con.executescript("""
                CREATE TABLE plugins(id,enabled,config_nonce);
                CREATE TABLE assets(source,source_id,page_index,original_path,file_size,storage_strategy,deletion_status);
            """)
        self.plugin = self.root / "storage/plugins/pixiv-watch"

    def invoke(self, *args):
        argv = [
            "manage.py",
            "--files-only",
            "--root",
            str(self.root),
            "--binary",
            "/bin/true",
            *args,
        ]
        with (
            patch.object(sys, "argv", argv),
            patch("deploy.manage.shutil.which", return_value="/bin/true"),
        ):
            manage.main()

    def test_lifecycle(self):
        self.invoke("install")
        self.assertEqual(json.loads((self.plugin / "plugin.json").read_text())["id"], "pixiv-watch")
        self.assertTrue((self.plugin / "watch/scheduler.py").exists())
        state = self.root / "storage/.pixiv-watch/state.json"
        state.write_text("{}")
        (self.plugin / "extra.txt").touch()
        self.invoke("install")
        self.assertFalse((self.plugin / "extra.txt").exists())
        snapshot = next((self.root / ".pixiv-watch-backups").glob("*/plugin/extra.txt")).parents[1]
        self.invoke("rollback", "--backup", snapshot.name)
        self.assertTrue((self.plugin / "extra.txt").exists())
        self.invoke("uninstall")
        self.assertFalse(self.plugin.exists())
        self.assertEqual(state.read_text(), "{}")

    def test_busy_install_is_refused(self):
        self.invoke("install")
        marker = self.root / "storage/.pixiv-watch/manual"
        marker.touch()
        with self.assertRaises(SystemExit):
            self.invoke("uninstall")
        self.assertTrue(self.plugin.is_dir())

    def test_units_match_selected_root(self):
        dest = self.root / "units"
        manage.render(self.root, Path("/bin/true"), dest)
        self.assertIn(str(self.root), (dest / "pixiv-watch.path").read_text())
        self.assertIn("/bin/true", (dest / "pixiv-watch.service").read_text())
