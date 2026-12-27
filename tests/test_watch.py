"""Run with the v1.1.0 Python SDK on PYTHONPATH, no network or real accounts."""

import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest import main as run_tests
from unittest.mock import patch

import main
import worker
from nyagallery_sdk import PluginContext
from watch import pagination, scheduler, state
from watch.errors import WatchError, classify
from watch.pixiv import settings


class ConfigTest(TestCase):
    def context(self, scope, uid=""):
        return PluginContext({"config": dict(scope=scope, uid=uid, phpsessid="123_example")})

    def test_public_never_uses_saved_secret(self):
        c = self.context("public", "23, 45，23")
        self.assertEqual(settings(c), (24, [("23", "show"), ("45", "show")]))
        self.assertNotIn("phpsessid", c.config)

    def test_scopes(self):
        self.assertEqual(settings(self.context("private"))[1], [("123", "hide")])
        self.assertEqual(settings(self.context("both"))[1], [("123", "hide"), ("123", "show")])
        self.assertEqual(settings(self.context("public_login", "999"))[1], [("999", "show")])
        for ctx in (
            self.context("private", "999"),
            self.context("public"),
            self.context("invalid"),
        ):
            with self.assertRaises(ValueError):
                settings(ctx)

    def test_bad_interval_or_missing_secret(self):
        c = self.context("private")
        c.config["interval_hours"] = 0
        with self.assertRaises(ValueError):
            settings(c)
        c.config.update(interval_hours=36, phpsessid="")
        with self.assertRaises(ValueError):
            settings(c)

    @patch.dict(os.environ, {"PIXIV_WATCH_JOB": "1"})
    def test_masked_and_animation(self):
        c = self.context("public", "123")
        c.http.get_json = lambda *a, **kw: {
            "body": {
                "total": 2,
                "works": [
                    dict(id="10001", isMasked=True),
                    dict(id="10002", illustType=2, pageCount=99),
                ],
            }
        }
        result = main.handle_service(c, "service:pixiv-watch", dict(index=0, offset=0))
        self.assertEqual(result["items"], {"10002": 1})
        self.assertEqual(result["masked"], 1)

    def test_generic_invocation_rejected(self):
        with self.assertRaises(PermissionError):
            main.scrape(self.context("private"), "pixiv:10001", {})

    def test_errors_do_not_expose_request_data(self):
        with self.assertRaises(WatchError) as result:
            ctx = self.context("private")
            ctx.http.get_json = lambda *args, **kwargs: self.fail("HTTP 429 sensitive-detail")
            main.bookmarks(ctx, {"index": 0, "offset": 0})
        self.assertEqual(str(result.exception), "pixiv-watch/rate_limit")
        self.assertEqual(classify("HTTP 401 from Pixiv"), "login")
        self.assertEqual(classify("HTTP 403", "anonymous"), "anonymous")
        self.assertEqual(classify("no space left on device"), "disk")

    def test_redirect_guard(self):
        from watch.compat import PixivOnly

        with self.assertRaises(PermissionError):
            PixivOnly().redirect_request(None, None, 302, "", {}, "https://example.org/")


class ScheduleTest(TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        folder = Path(t.name)
        patches = [
            patch.object(state, "CHECKPOINT", folder / "state.json"),
            patch.object(state, "STATE", folder),
            patch.object(state, "STORAGE", folder),
            patch("watch.scheduler.time.sleep"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        with closing(sqlite3.connect(folder / "nyagallery-v2.db")) as db:
            db.executescript("""
                CREATE TABLE plugins(id,enabled,config_nonce);
                INSERT INTO plugins VALUES('pixiv-watch',1,x'01');
                CREATE TABLE assets(source,source_id,page_index,original_path,file_size,storage_strategy,deletion_status);
                INSERT INTO assets VALUES('pixiv','10000',0,'original/p',1,'local',NULL);
                INSERT INTO assets VALUES('pixiv','10000',1,'original/absent',1,'local',NULL);
                INSERT INTO assets VALUES('pixiv','10001',0,'original/p',1,'local',NULL);
                INSERT INTO assets VALUES('pixiv','10002',0,'p',1,'local','trash');
            """)
        (folder / "original").mkdir()
        (folder / "original/p").write_bytes(b"x")

    def test_resume_and_skip(self):
        self.assertEqual(state.existing("10000"), {0})
        self.assertEqual(state.existing("10002"), {0})
        page = dict(hours=12, sources=1, count=1, total=2, items={"10001": 1}, masked=0)
        with (
            patch("watch.gallery.read_page", side_effect=[page, RuntimeError()]),
            self.assertRaises(SystemExit),
        ):
            scheduler.tick("dummy")
        st = json.loads(state.CHECKPOINT.read_text())
        self.assertEqual(st["offset"], 1)
        st["next"] = 0
        state.save(st)
        with (
            patch("watch.gallery.read_page", return_value=page) as read,
            patch("watch.gallery.sync") as sync,
        ):
            scheduler.tick("dummy")
            scheduler.tick("dummy")
            read.assert_called_once_with("dummy", 0, 1)
            sync.assert_not_called()
        st = json.loads(state.CHECKPOINT.read_text())
        self.assertEqual(st["next"] - st["finished"], 43200)

    def test_manual_sync_ignores_deadline_once(self):
        deadline = int(time.time()) + 7200
        state.save(dict(rev=state.revision(), next=deadline))
        self.assertEqual(state.control("update")["phase"], "pending")
        self.assertEqual(state.control("update")["phase"], "pending")

        def page(*args):
            self.assertEqual(state.control("update")["phase"], "listing")
            return dict(hours=24, sources=1, count=1, total=1, items={"10001": 1}, masked=0)

        with patch("watch.gallery.read_page", side_effect=page) as read:
            worker.run("dummy")
            worker.run("dummy")
            read.assert_called_once()
        result = state.control("status")
        self.assertEqual(
            (result["phase"], result["skipped"], result["next"]), ("idle", 1, deadline)
        )
        self.assertNotIn("queue", result)

    def test_partial_pages(self):
        page = dict(hours=24, sources=1, count=1, total=1, items={"10000": 2}, masked=0)

        def fill(*args):
            (state.STORAGE / "original/absent").write_bytes(b"y")

        with (
            patch("watch.gallery.read_page", return_value=page),
            patch("watch.gallery.command"),
            patch("watch.gallery.sync", side_effect=fill) as sync,
        ):
            scheduler.tick("dummy")
            sync.assert_called_once_with("dummy", "10000", {0})
        self.assertEqual(state.existing("10000"), {0, 1})

    def test_mixed_trash_suppresses_only_deleted_page(self):
        with closing(sqlite3.connect(state.STORAGE / "nyagallery-v2.db")) as db:
            db.execute("insert into assets values ('pixiv','10000',2,'gone',1,'local','trash')")
            db.commit()
        self.assertEqual(state.existing("10000"), {0, 2})

    def test_second_source_error_preserves_offset(self):
        page = dict(hours=24, sources=2, count=1, total=1, items={"10001": 1}, masked=0)
        with (
            patch("watch.gallery.read_page", side_effect=[page, WatchError("rate_limit")]),
            self.assertRaises(SystemExit),
        ):
            scheduler.tick("dummy")
        self.assertEqual(state.control("status")["error"], "rate_limit")
        self.assertEqual(state.control("status")["phase"], "retry")
        with patch("watch.gallery.read_page", return_value=page) as read:
            scheduler.tick("dummy", manual=True)
        read.assert_called_once_with("dummy", 1, 0)
        self.assertEqual(state.control("status")["error"], "")

    def test_partial_download_backoff(self):
        page = dict(hours=24, sources=1, count=1, total=2, items={"10000": 2}, masked=0)
        with (
            patch("watch.gallery.read_page", return_value=page),
            patch("watch.gallery.sync", side_effect=WatchError("disk")),
            self.assertRaises(SystemExit),
        ):
            scheduler.tick("dummy")
        self.assertEqual(state.read_state()["queue"], {"10000": 2})
        self.assertEqual(state.control("status")["error"], "disk")

    def test_recent_sources_and_shifted_head(self):
        now = int(time.time())
        state.save(
            dict(rev=state.revision(), last_full=now - 500, heads={"0": ["10001"], "1": ["10002"]})
        )
        responses = [["10001", "10001"], ["10001", "10001", "10002"]]

        def page(binary, index, offset):
            pid = responses[index][offset]
            return dict(hours=24, sources=2, count=1, total=8, items={pid: 1}, masked=0)

        with patch("watch.gallery.read_page", side_effect=page) as read:
            scheduler.tick("dummy")
        self.assertEqual(
            [call.args[1:] for call in read.call_args_list],
            [(0, 0), (0, 1), (1, 0), (1, 1), (1, 2)],
        )
        result = state.read_state()
        self.assertEqual(result["mode"], "recent")
        self.assertEqual(result["last_full"], now - 500)
        self.assertEqual(result["pages_read"], 5)
        self.assertEqual(result["heads"], {"0": ["10001"], "1": ["10001"]})

    def test_weekly_and_failed_passes_force_full(self):
        now = int(time.time())
        for previous in (
            {},
            {"last_full": now - pagination.FULL_INTERVAL},
            {"last_full": now - 1, "failed": 1},
        ):
            state.save(dict(rev=state.revision(), **previous))
            page = dict(hours=24, sources=1, count=1, total=3, items={"10001": 1}, masked=0)
            with patch("watch.gallery.read_page", return_value=page) as read:
                scheduler.tick("dummy")
            self.assertEqual(read.call_count, 3)
            self.assertEqual(state.read_state()["mode"], "full")
            self.assertGreaterEqual(state.read_state()["last_full"], now)

    def test_legacy_upgrade_and_full_override(self):
        for limit, expected in [(2, 2), (0, 4)]:
            state.save(dict(rev=state.revision(), finished=int(time.time()) - 60))
            page = dict(
                hours=24,
                sources=1,
                count=1,
                total=4,
                items={"10001": 1},
                masked=0,
                recent_pages=limit,
            )
            with patch("watch.gallery.read_page", return_value=page) as read:
                scheduler.tick("dummy")
            self.assertEqual(read.call_count, expected)


if __name__ == "__main__":
    run_tests()
