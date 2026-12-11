"""The updater's pure rules: semver, a fake release, a zip and user data.

No test here opens a socket or a window. The opener is a fake response; the
release JSON is a dict; the zip is written in a temporary folder.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
import zipfile
from unittest import mock

from vanta.core import updates


class Response:
    def __init__(self, data, headers=None):
        self._stream = io.BytesIO(data)
        self.headers = headers or {}
        self.closed = False

    def read(self, amount=-1):
        return self._stream.read(amount)

    def close(self):
        self.closed = True


def opener_for(routes):
    """A fake URL opener keyed by the URL's last path component."""
    calls = []

    def opener(request, timeout=0):
        url = getattr(request, "full_url", request)
        calls.append(url)
        key = url.rsplit("/", 1)[-1]
        value = routes.get(key, routes.get(url))
        if isinstance(value, Exception):
            raise value
        if isinstance(value, Response):
            return value
        if isinstance(value, bytes):
            return Response(value)
        raise AssertionError("no fake response for %s" % url)

    opener.calls = calls
    return opener


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as bundle:
        for name, data in files.items():
            bundle.writestr(name, data)
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def payload(version="v0.5.0", digest="", checksum_asset=False,
            asset_name="VANTA-0.5.0-win64.zip", body="Changes here."):
    assets = [{
        "name": asset_name,
        "browser_download_url": "https://example.test/" + asset_name,
        "size": 123,
    }]
    if digest:
        assets[0]["digest"] = "sha256:" + digest
    if checksum_asset:
        assets.append({
            "name": "SHA256SUMS.txt",
            "browser_download_url": "https://example.test/SHA256SUMS.txt",
        })
    return {
        "tag_name": version,
        "published_at": "2026-12-06T10:00:00Z",
        "body": body,
        "html_url": "https://github.com/ezurinho/vanta/releases/tag/" + version,
        "assets": assets,
    }


class SemverTest(unittest.TestCase):
    def test_parse_accepts_the_tags_github_uses(self):
        self.assertEqual(str(updates.parse_version("v0.4.0")), "0.4.0")
        self.assertEqual(str(updates.parse_version("1.2.3-beta.1")),
                         "1.2.3-beta.1")
        self.assertEqual(str(updates.parse_version("1.2.3+build.5")), "1.2.3")
        self.assertIsNone(updates.parse_version("not-a-version"))
        self.assertIsNone(updates.parse_version(None))

    def test_numeric_parts_compare_as_numbers(self):
        self.assertGreater(updates.compare_versions("0.10.0", "0.9.9"), 0)
        self.assertLess(updates.compare_versions("1.0.0", "1.0.1"), 0)
        self.assertEqual(updates.compare_versions("v1.0.0", "1.0.0"), 0)
        self.assertTrue(updates.is_newer("1.0.0", "0.9.9"))
        self.assertFalse(updates.is_newer("1.0.0", "1.0.0"))

    def test_a_prerelease_is_older_than_its_release(self):
        self.assertGreater(updates.compare_versions("1.0.0", "1.0.0-rc.1"), 0)
        self.assertLess(updates.compare_versions("1.0.0-rc.1", "1.0.0"), 0)
        self.assertGreater(updates.compare_versions("1.0.0-beta.2",
                                                     "1.0.0-beta.1"), 0)
        self.assertLess(updates.compare_versions("1.0.0-beta.1",
                                                  "1.0.0-beta.2"), 0)

    def test_a_broken_version_is_an_error_not_a_silent_downgrade(self):
        with self.assertRaises(updates.UpdateError):
            updates.compare_versions("newest", "0.4.0")


class ReleaseJsonTest(unittest.TestCase):
    def test_a_release_reports_version_date_changelog_and_asset(self):
        data = payload(digest="a" * 64)
        check = updates.parse_release(data, "0.4.0")
        self.assertTrue(check.available)
        self.assertEqual(check.version, "0.5.0")
        self.assertEqual(check.date, "2026-12-06")
        self.assertEqual(check.changelog, "Changes here.")
        self.assertEqual(check.asset.name, "VANTA-0.5.0-win64.zip")
        self.assertEqual(check.asset.sha256, "a" * 64)

    def test_a_same_version_is_up_to_date(self):
        check = updates.parse_release(payload("v0.4.0"), "0.4.0")
        self.assertFalse(check.available)

    def test_the_checksum_can_be_published_in_the_release_body(self):
        data = payload(body="hash: %s  VANTA-0.5.0-win64.zip"
                       % ("b" * 64))
        check = updates.parse_release(data, "0.4.0")
        self.assertEqual(check.asset.sha256, "b" * 64)

    def test_a_checksum_asset_is_kept_for_the_download(self):
        check = updates.parse_release(payload(checksum_asset=True), "0.4.0")
        self.assertIsNotNone(check.checksum_asset)
        self.assertEqual(check.checksum_asset.name, "SHA256SUMS.txt")

    def test_a_broken_release_is_a_clean_error(self):
        with self.assertRaises(updates.ReleaseError):
            updates.parse_release({"tag_name": "nightly"}, "0.4.0")

    def test_a_release_without_a_zip_is_still_readable(self):
        data = payload()
        data["assets"] = []
        check = updates.parse_release(data, "0.4.0")
        self.assertTrue(check.available)
        self.assertIsNone(check.asset)


class CheckNetworkTest(unittest.TestCase):
    def test_a_fake_github_response_is_enough(self):
        body = json.dumps(payload(digest="c" * 64)).encode()
        opener = opener_for({"latest": Response(body)})
        check = updates.check_for_update("0.4.0", opener=opener)
        self.assertTrue(check.available)
        self.assertFalse(any("token" in url.lower()
                             for url in opener.calls))

    def test_no_network_is_a_clean_sentence(self):
        opener = opener_for({"latest": urllib.error.URLError("offline")})
        with self.assertRaises(updates.UpdateNetworkError) as caught:
            updates.check_for_update("0.4.0", opener=opener)
        self.assertIn("could not reach GitHub", str(caught.exception))

    def test_a_broken_json_is_not_a_traceback(self):
        opener = opener_for({"latest": Response(b"<html>")})
        with self.assertRaises(updates.ReleaseError):
            updates.check_for_update("0.4.0", opener=opener)


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.archive = os.path.join(self.tmp.name, "update.zip")
        self.digest = make_zip(self.archive, {
            "VANTA/program.py": "print('new')\n",
            "VANTA/readme.txt": "new\n",
        })
        with open(self.archive, "rb") as handle:
            self.zip_bytes = handle.read()

    def test_a_verified_zip_is_extracted_only_after_the_hash(self):
        check = updates.parse_release(payload(digest=self.digest), "0.4.0")
        opener = opener_for({
            "VANTA-0.5.0-win64.zip": Response(self.zip_bytes),
        })
        downloaded = updates.download_update(
            check, opener=opener, temp_dir=self.tmp.name)
        self.addCleanup(downloaded.cleanup)
        self.assertTrue(os.path.isfile(os.path.join(downloaded.root,
                                                    "program.py")))
        self.assertEqual(downloaded.sha256, self.digest)

    def test_a_bad_hash_is_discarded(self):
        check = updates.parse_release(payload(digest="d" * 64), "0.4.0")
        opener = opener_for({
            "VANTA-0.5.0-win64.zip": Response(self.zip_bytes),
        })
        with self.assertRaises(updates.ChecksumError):
            updates.download_update(check, opener=opener, temp_dir=self.tmp.name)
        leftovers = [name for name in os.listdir(self.tmp.name)
                     if name.startswith("vanta-update-")]
        self.assertEqual(leftovers, [])

    def test_a_checksum_asset_is_fetched_and_matched(self):
        check = updates.parse_release(payload(checksum_asset=True), "0.4.0")
        sums = ("%s  VANTA-0.5.0-win64.zip\n" % self.digest).encode()
        opener = opener_for({
            "VANTA-0.5.0-win64.zip": Response(self.zip_bytes),
            "SHA256SUMS.txt": Response(sums),
        })
        downloaded = updates.download_update(
            check, opener=opener, temp_dir=self.tmp.name)
        self.addCleanup(downloaded.cleanup)
        self.assertEqual(downloaded.sha256, self.digest)

    def test_a_missing_hash_refuses_the_update(self):
        check = updates.parse_release(payload(), "0.4.0")
        opener = opener_for({
            "VANTA-0.5.0-win64.zip": Response(self.zip_bytes),
        })
        with self.assertRaises(updates.ReleaseError):
            updates.download_update(check, opener=opener, temp_dir=self.tmp.name)

    def test_an_unsafe_zip_path_is_refused(self):
        bad = os.path.join(self.tmp.name, "bad.zip")
        with zipfile.ZipFile(bad, "w") as bundle:
            bundle.writestr("../outside.txt", "x")
        with self.assertRaises(updates.ReleaseError):
            updates.extract_zip(bad, os.path.join(self.tmp.name, "out"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name,
                                                     "outside.txt")))


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        self.source = os.path.join(root, "source")
        self.target = os.path.join(root, "install")
        self.data = os.path.join(root, "data")
        os.makedirs(os.path.join(self.source, "VANTA", "profiles"))
        os.makedirs(os.path.join(self.target, "profiles"))
        os.makedirs(os.path.join(self.data, "profiles"))
        os.makedirs(os.path.join(self.data, "logs"))
        os.makedirs(os.path.join(self.data, "playstyles"))
        with open(os.path.join(self.source, "VANTA", "program.py"), "w") as fh:
            fh.write("new program\n")
        with open(os.path.join(self.source, "VANTA", "settings.json"), "w") as fh:
            fh.write('{"from":"zip"}\n')
        with open(os.path.join(self.source, "VANTA", "profiles", "new.txt"),
                  "w") as fh:
            fh.write("from zip\n")
        with open(os.path.join(self.target, "program.py"), "w") as fh:
            fh.write("old program\n")
        with open(os.path.join(self.target, "settings.json"), "w") as fh:
            fh.write('{"user":true}\n')
        with open(os.path.join(self.target, "profiles", "mine.txt"), "w") as fh:
            fh.write("my profile\n")
        with open(os.path.join(self.data, "settings.json"), "w") as fh:
            fh.write('{"user":true}\n')
        with open(os.path.join(self.data, "profiles", "mine.txt"), "w") as fh:
            fh.write("my profile\n")
        with open(os.path.join(self.data, "logs", "session.jsonl"), "w") as fh:
            fh.write("my log\n")
        with open(os.path.join(self.data, "playstyles", "mine.pyla"), "w") as fh:
            fh.write("my style\n")
        with open(os.path.join(self.data, "learning.json"), "w") as fh:
            fh.write('{"learned":true}\n')

    def test_program_files_are_replaced_and_user_data_is_untouched(self):
        before = {}
        for folder, _dirs, files in os.walk(self.data):
            for name in files:
                path = os.path.join(folder, name)
                with open(path, "rb") as handle:
                    before[path] = handle.read()
        with open(os.path.join(self.target, "settings.json"), "rb") as handle:
            target_settings = handle.read()
        with open(os.path.join(self.target, "profiles", "mine.txt"), "rb") as handle:
            target_profile = handle.read()

        copied = updates.apply_extracted(self.source, self.target,
                                         data_dir=self.data)

        self.assertIn("program.py", copied)
        with open(os.path.join(self.target, "program.py")) as handle:
            self.assertEqual(handle.read(), "new program\n")
        with open(os.path.join(self.target, "settings.json"), "rb") as handle:
            self.assertEqual(handle.read(), target_settings)
        with open(os.path.join(self.target, "profiles", "mine.txt"), "rb") as handle:
            self.assertEqual(handle.read(), target_profile)
        for path, content in before.items():
            with open(path, "rb") as handle:
                self.assertEqual(handle.read(), content, path)

    def test_a_guard_stops_a_staged_update_and_keeps_it(self):
        check = updates.parse_release(payload(digest="e" * 64), "0.4.0")
        downloaded = updates.Downloaded(
            check=check,
            archive="",
            root=self.source,
            sha256="e" * 64,
            temp_dir=self.tmp.name,
        )
        updates.stage_update(downloaded, data_dir=self.data,
                             target=self.target)
        self.assertIsNotNone(updates.pending_update(self.data))
        with self.assertRaises(updates.UpdateBlocked):
            updates.apply_pending_update(data_dir=self.data, target=self.target,
                                         guard=lambda: True)
        self.assertIsNotNone(updates.pending_update(self.data))
        result = updates.apply_pending_update(data_dir=self.data,
                                              target=self.target)
        self.assertIsNotNone(result)
        self.assertIsNone(updates.pending_update(self.data))

    def test_a_pending_older_than_the_installed_version_is_discarded(self):
        check = updates.parse_release(payload(digest="d" * 64), "0.4.0")
        downloaded = updates.Downloaded(check=check, archive="",
                                        root=self.source, sha256="d" * 64,
                                        temp_dir=self.tmp.name)
        updates.stage_update(downloaded, data_dir=self.data,
                             target=self.target)
        result = updates.apply_pending_update(data_dir=self.data,
                                              target=self.target,
                                              installed="0.6.0")
        self.assertIsNone(result)
        self.assertIsNone(updates.pending_update(self.data))
        with open(os.path.join(self.target, "program.py")) as handle:
            self.assertEqual(handle.read(), "old program\n")

    def test_a_manifest_from_a_newer_origin_is_not_applied_over_it(self):
        check = updates.parse_release(payload("v0.5.0", digest="c" * 64),
                                      "0.6.0")
        downloaded = updates.Downloaded(check=check, archive="",
                                        root=self.source, sha256="c" * 64,
                                        temp_dir=self.tmp.name)
        updates.stage_update(downloaded, data_dir=self.data,
                             target=self.target)
        self.assertIsNone(updates.apply_pending_update(data_dir=self.data,
                                                       target=self.target))
        self.assertIsNone(updates.pending_update(self.data))
        with open(os.path.join(self.target, "program.py")) as handle:
            self.assertEqual(handle.read(), "old program\n")

    def test_staging_keeps_the_changelog_for_a_later_start(self):
        check = updates.parse_release(payload(digest="b" * 64,
                                               body="Fixes and clarity."),
                                      "0.4.0")
        downloaded = updates.Downloaded(check=check, archive="",
                                        root=self.source, sha256="b" * 64,
                                        temp_dir=self.tmp.name)
        manifest = updates.stage_update(downloaded, data_dir=self.data,
                                        target=self.target)
        self.assertEqual(manifest["changelog"], "Fixes and clarity.")
        from vanta.core.update_worker import UpdateController
        controller = UpdateController(current="0.4.0", repo="owner/repo",
                                      data_dir=self.data, target=self.target)
        self.assertEqual(controller.state.phase, "ready")
        self.assertEqual(controller.state.pending_changelog,
                         "Fixes and clarity.")

    def test_a_live_session_blocks_the_core_from_applying(self):
        from vanta.core.session_lock import SessionLock
        check = updates.parse_release(payload(digest="a" * 64), "0.4.0")
        downloaded = updates.Downloaded(check=check, archive="",
                                        root=self.source, sha256="a" * 64,
                                        temp_dir=self.tmp.name)
        updates.stage_update(downloaded, data_dir=self.data,
                             target=self.target)
        live = SessionLock(kind="live", armed=True, data_dir=self.data)
        self.assertTrue(live.acquire())
        try:
            with self.assertRaises(updates.UpdateBlocked):
                updates.apply_pending_update(data_dir=self.data,
                                             target=self.target)
        finally:
            live.release()
        self.assertIsNotNone(updates.pending_update(self.data))
        with open(os.path.join(self.target, "program.py")) as handle:
            self.assertEqual(handle.read(), "old program\n")
        self.assertIsNotNone(updates.apply_pending_update(data_dir=self.data,
                                                          target=self.target))

    def test_a_failed_replace_restores_the_files_already_changed(self):
        source = os.path.join(self.tmp.name, "rollback-source")
        os.makedirs(source)
        for name, text in (("program.py", "new program\n"),
                           ("other.py", "new other\n")):
            with open(os.path.join(source, name), "w") as fh:
                fh.write(text)
            with open(os.path.join(self.target, name), "w") as fh:
                fh.write("old %s\n" % name)
        real_replace = os.replace

        def fail_on_later_file(old, new):
            if os.path.basename(new) == "program.py":
                raise OSError("locked")
            return real_replace(old, new)

        with mock.patch("vanta.core.updates.os.replace",
                        side_effect=fail_on_later_file):
            with self.assertRaises(updates.UpdateError):
                updates.apply_extracted(source, self.target,
                                         data_dir=self.data)
        with open(os.path.join(self.target, "program.py")) as fh:
            self.assertEqual(fh.read(), "old program.py\n")
        with open(os.path.join(self.target, "other.py")) as fh:
            self.assertEqual(fh.read(), "old other.py\n")


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.archive = os.path.join(self.tmp.name, "update.zip")
        self.digest = make_zip(self.archive, {
            "VANTA/program.py": "print('new')\\n",
        })
        with open(self.archive, "rb") as handle:
            self.zip_bytes = handle.read()
        self.data = os.path.join(self.tmp.name, "data")
        self.target = os.path.join(self.tmp.name, "install")
        os.makedirs(self.target, exist_ok=True)

    def _controller(self, mode):
        from vanta.core.update_worker import UpdateController
        body = json.dumps(payload(digest=self.digest)).encode()
        opener = opener_for({
            "latest": Response(body),
            "VANTA-0.5.0-win64.zip": Response(self.zip_bytes),
        })
        return UpdateController(current="0.4.0", repo="ezurinho/vanta",
                                mode=mode, data_dir=self.data,
                                target=self.target, opener=opener)

    def _settle(self, controller):
        import time
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            controller.poll()
            if controller.state.phase in ("available", "ready", "error"):
                if not controller.busy:
                    return controller.state
            time.sleep(0.005)
        self.fail("the update lane never settled: %s" % controller.state.phase)

    def test_notify_checks_without_downloading(self):
        controller = self._controller("notify")
        controller.start_check()
        state = self._settle(controller)
        self.assertEqual(state.phase, "available")
        self.assertIsNone(updates.pending_update(self.data))

    def test_stage_downloads_verifies_and_keeps_the_zip_for_restart(self):
        controller = self._controller("stage")
        controller.start_check()
        state = self._settle(controller)
        self.assertEqual(state.phase, "ready")
        staged = updates.pending_update(self.data)
        self.assertIsNotNone(staged)
        self.assertEqual(staged["version"], "0.5.0")
        result = updates.apply_pending_update(data_dir=self.data,
                                              target=self.target)
        self.assertIsNotNone(result)
        with open(os.path.join(self.target, "program.py")) as handle:
            self.assertEqual(handle.read(), "print('new')\\n")


class SessionLockTest(unittest.TestCase):
    def test_a_live_lock_is_visible_and_released_cleanly(self):
        from vanta.core.session_lock import SessionLock, active_session
        with tempfile.TemporaryDirectory() as folder:
            lock = SessionLock(kind="shadow", data_dir=folder, pid=os.getpid())
            self.assertTrue(lock.acquire())
            seen = active_session(folder)
            self.assertIsNotNone(seen)
            self.assertEqual(seen["kind"], "shadow")
            lock.release()
            self.assertIsNone(active_session(folder))

    def test_an_old_lock_with_a_live_pid_is_still_authoritative(self):
        from vanta.core.session_lock import SessionLock, active_session
        with tempfile.TemporaryDirectory() as folder:
            lock = SessionLock(kind="live", armed=True, data_dir=folder,
                               pid=os.getpid())
            self.assertTrue(lock.acquire())
            path = os.path.join(folder, "session.lock")
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            payload["started"] = 0
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            self.assertIsNotNone(active_session(folder))
            lock.release()

    def test_a_lock_whose_process_is_gone_is_removed(self):
        from vanta.core.session_lock import active_session
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "session.lock")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"pid": 0, "started": 0}, handle)
            self.assertIsNone(active_session(folder))
            self.assertFalse(os.path.exists(path))


class HandoffTest(unittest.TestCase):
    def test_frozen_helper_is_a_temp_copy_started_without_a_console(self):
        from vanta.core import update_handoff
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch("vanta.core.update_handoff.pending_update",
                           return_value={"version": "0.5.0"}), \
                mock.patch("vanta.core.update_handoff.sys.frozen", True,
                           create=True), \
                mock.patch("vanta.core.update_handoff._forget_old_helpers"), \
                mock.patch("vanta.core.update_handoff._helper_folders",
                           return_value=[folder]), \
                mock.patch("vanta.core.update_handoff.shutil.copy2") as copy, \
                mock.patch("vanta.core.update_handoff.subprocess.Popen") as run:
            self.assertTrue(update_handoff.launch_helper(parent_pid=123,
                                                         relaunch=True))
        copy.assert_called_once()
        command = run.call_args.args[0]
        self.assertTrue(command[0].startswith(tempfile.gettempdir()))
        self.assertIn("--apply-update", command)
        self.assertIn("--parent-pid", command)
        self.assertIn("--relaunch", command)
        self.assertEqual(command[command.index("--parent-pid") + 1], "123")
        if os.name == "nt":
            self.assertIn("creationflags", run.call_args.kwargs)


    def test_the_frozen_helper_reports_a_disk_error_cleanly(self):
        from vanta.core import update_handoff
        with mock.patch("vanta.core.update_handoff.wait_for_parent",
                        return_value=True), \
                mock.patch("vanta.core.session_lock.active_session",
                           return_value=None), \
                mock.patch("vanta.core.update_handoff.apply_pending_update",
                           side_effect=OSError("read-only")), \
                mock.patch("vanta.core.update_handoff._log") as log:
            self.assertEqual(update_handoff.apply_after_parent(1), 4)
        self.assertIn("read-only", log.call_args.args[0])


class CliTest(unittest.TestCase):
    def test_check_reports_update_and_its_exit_code(self):
        from vanta import __main__ as cli
        check = updates.parse_release(payload(digest="f" * 64), "0.4.0")
        with mock.patch("vanta.core.updates.check_for_update",
                        return_value=check):
            with mock.patch("builtins.print") as printed:
                code = cli.update_check()
        self.assertEqual(code, updates.EXIT_UPDATE)
        self.assertIn("0.5.0", printed.call_args.args[0])

    def test_check_reports_up_to_date_with_zero(self):
        from vanta import __main__ as cli
        check = updates.parse_release(payload("v0.4.0"), "0.4.0")
        with mock.patch("vanta.core.updates.check_for_update",
                        return_value=check):
            with mock.patch("builtins.print"):
                code = cli.update_check()
        self.assertEqual(code, updates.EXIT_UP_TO_DATE)

    def test_update_without_check_is_a_usage_error(self):
        from vanta import __main__ as cli
        self.assertEqual(cli.main(["--update"]), updates.EXIT_USAGE)

    def test_network_failure_has_its_own_exit_code(self):
        from vanta import __main__ as cli
        with mock.patch("vanta.core.updates.check_for_update",
                        side_effect=updates.UpdateNetworkError("offline")):
            with mock.patch("builtins.print"):
                code = cli.update_check()
        self.assertEqual(code, updates.EXIT_NETWORK)

    def test_main_dispatches_update_check_without_a_window(self):
        from vanta import __main__ as cli
        with mock.patch("vanta.__main__.update_check", return_value=10) as run:
            self.assertEqual(cli.main(["--update", "--check"]), 10)
        run.assert_called_once_with(None, "en")

    def test_check_reads_the_saved_repository_when_no_flag_is_given(self):
        from vanta import __main__ as cli
        with mock.patch("vanta.core.resources.load_settings",
                        return_value={"update_repo": "owner/custom"}):
            with mock.patch("vanta.core.updates.check_for_update",
                            side_effect=updates.UpdateNetworkError("offline")) as run:
                with mock.patch("builtins.print"):
                    cli.update_check()
        self.assertEqual(run.call_args.kwargs["repo"], "owner/custom")


class AssetChoiceTest(unittest.TestCase):
    def test_a_source_archive_is_never_offered(self):
        data = payload()
        data["assets"] = [{
            "name": "source.zip",
            "browser_download_url": "https://example.test/source.zip",
            "size": 1,
        }]
        self.assertIsNone(updates.parse_release(data, "0.4.0").asset)

    def test_the_windows_zip_wins_over_a_source_zip(self):
        data = payload()
        data["assets"].append({
            "name": "vanta-0.5.0-source.zip",
            "browser_download_url": "https://example.test/vanta-source.zip",
            "size": 1,
        })
        self.assertEqual(updates.parse_release(data, "0.4.0").asset.name,
                         "VANTA-0.5.0-win64.zip")


if __name__ == "__main__":
    unittest.main()
