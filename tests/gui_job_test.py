#!/usr/bin/env python3
"""Stopping a job and closing the window, on the real Tk window with small stand-in tools: the window
never freezes, never kills a tool without asking, and closes itself when the tool has ended. Also the
check that a packaged engine file is the one the package was built with."""
import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_profile = tempfile.TemporaryDirectory()
os.environ["APPDATA"] = _profile.name  # never the owner's own settings

import tkinter as tk  # noqa: E402
from tkinter import messagebox  # noqa: E402

import recovery_gui as gui  # noqa: E402

# argv: stop file, seconds from the stop request to the end, exit code
POLITE = """
import os, sys, time
print("copying", flush=True)
while not os.path.exists(sys.argv[1]):
    time.sleep(0.02)
time.sleep(float(sys.argv[2]))
os.remove(sys.argv[1])
sys.exit(int(sys.argv[3]))
"""
STALLED = """
import time
print("copying", flush=True)
time.sleep(120)
"""


class JobTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.stop_file = str(self.dir / "image.img.stop")
        gui.save_settings({})  # English, whatever the test before this one chose
        self.app = gui.app_class()()
        self.app.tools = {key: sys.executable for key in gui.TOOL_NAMES}
        self.addCleanup(self.end)
        self.asked = []
        self.answers = []
        patch = mock.patch.object(messagebox, "askyesno", self.ask)
        patch.start()
        self.addCleanup(patch.stop)

    def end(self):
        if self.open():
            job = self.app.job
            if job:
                job["proc"].kill()
                job["proc"].wait()
            self.app.destroy()

    def ask(self, title, text):
        self.asked.append(text)
        return self.answers.pop(0)

    def open(self):
        try:
            return bool(self.app.winfo_exists())
        except tk.TclError:
            return False

    def pump(self, until, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.open():
                self.app.update()
            if until():
                return True
            time.sleep(0.01)
        return False

    def start(self, script, *args, tool="imager"):
        path = self.dir / "tool.py"
        path.write_text(script, encoding="utf-8")
        self.app._start(tool, lambda: [str(path), *map(str, args)],
                        stop_file=self.stop_file if tool == "imager" else None)
        self.assertTrue(self.pump(lambda: "copying\n" in self.log().split("$ ")[-1]))
        return self.app.job["proc"]

    def log(self):
        return self.app.log.get("1.0", "end")

    def button(self):
        return str(self.app.stop_button.cget("text"))

    def close(self):
        """Press the X; the handler itself must return at once."""
        before = time.monotonic()
        self.app._on_close()
        self.assertLess(time.monotonic() - before, 1.0)

    def test_stop_is_clean_and_leaves_the_window_open(self):
        self.start(POLITE, self.stop_file, 0.2, 5)
        self.assertEqual(self.button(), self.app.t("stop"))
        self.app._stop()
        self.assertEqual(self.button(), self.app.t("force_stop"))
        self.assertTrue(self.pump(lambda: self.app.job is None))
        self.assertTrue(self.open())
        self.assertIn(self.app.t("exit_5"), self.log())
        self.assertEqual(self.button(), self.app.t("stop"))
        self.assertEqual(self.asked, [])

    def test_close_waits_for_the_tool_without_freezing(self):
        proc = self.start(POLITE, self.stop_file, 1.5, 5)
        self.answers = [True]
        self.close()
        ticks = []
        self.app.after(200, lambda: ticks.append(proc.poll()))
        self.assertTrue(self.pump(lambda: ticks))
        self.assertEqual(ticks, [None])  # the window was alive while the tool was finishing
        self.assertTrue(self.pump(lambda: not self.open()))
        self.assertEqual(proc.wait(), 5)

    def test_a_language_change_keeps_the_force_stop_button(self):
        self.start(POLITE, self.stop_file, 1, 5)
        self.app._stop()
        self.app._set_language("sv")
        self.assertEqual(self.button(), gui.TEXTS["sv"]["force_stop"])
        self.assertTrue(self.pump(lambda: self.app.job is None))

    def test_a_stalled_tool_is_only_killed_when_the_user_says_so(self):
        proc = self.start(STALLED)
        self.answers = [True, False, True]
        self.close()
        self.assertFalse(self.pump(lambda: proc.poll() is not None, seconds=1))
        self.close()  # asks to force it: no
        self.assertFalse(self.pump(lambda: proc.poll() is not None, seconds=0.5))
        self.assertTrue(self.open())
        self.app._stop()  # asks again: yes
        self.assertTrue(self.pump(lambda: not self.open()))
        self.assertIsNotNone(proc.wait())
        self.assertEqual(self.asked[1:], [gui.TEXTS["en"]["force_confirm"]] * 2)
        self.assertFalse(os.path.exists(self.stop_file))

    def test_a_problem_while_closing_stays_on_screen(self):
        self.start(POLITE, self.stop_file, 0.1, 4)
        self.answers = [True]
        self.close()
        self.assertTrue(self.pump(lambda: self.app.job is None))
        self.assertTrue(self.open())
        self.assertIn(self.app.t("close_kept"), self.log())
        self.assertFalse(self.app.closing)
        self.close()
        self.assertFalse(self.open())

    def test_saying_no_to_close_changes_nothing(self):
        proc = self.start(STALLED)
        self.answers = [False]
        self.close()
        self.assertIsNone(proc.poll())
        self.assertFalse(self.app.closing)
        self.assertFalse(os.path.exists(self.stop_file))

    def test_other_tools_are_ended_after_the_question(self):
        proc = self.start(STALLED, tool="carver")
        self.answers = [False, True]
        self.app._stop()
        self.assertIsNone(proc.poll())
        self.close()
        self.assertTrue(self.pump(lambda: not self.open()))
        self.assertIsNotNone(proc.poll())

    def test_a_changed_engine_is_not_started(self):
        with mock.patch.object(gui, "FROZEN", True), \
                mock.patch.object(gui, "check_engine", return_value="engine_changed"), \
                mock.patch.object(messagebox, "showerror") as error:
            self.app._start("carver", lambda: ["--version"])
        self.assertIsNone(self.app.job)
        self.assertIn(gui.TOOL_NAMES["carver"], error.call_args.args[1])


class PackageTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = folder.name
        os.mkdir(os.path.join(self.base, "engine"))
        self.exe = os.path.join(self.base, "engine", "imager.exe")
        Path(self.exe).write_bytes(b"engine")

    def manifest(self, text):
        Path(self.base, "manifest.json").write_text(text, encoding="utf-8")

    def test_engine_check(self):
        self.assertEqual(gui.check_engine(self.exe, self.base), "no_manifest")
        entry = {"path": "engine/imager.exe", "sha256": hashlib.sha256(b"engine").hexdigest()}
        self.manifest(json.dumps({"commit": "0123456789", "files": [entry]}))
        self.assertIsNone(gui.check_engine(self.exe, self.base))
        with mock.patch.object(gui, "FROZEN", True), \
                mock.patch.object(sys, "executable", os.path.join(self.base, "gui.exe")):
            self.assertEqual(gui.version_text(), gui.VERSION + " (0123456)")
        Path(self.exe).write_bytes(b"Engine")
        self.assertEqual(gui.check_engine(self.exe, self.base), "engine_changed")

    def test_a_manifest_that_does_not_vouch_for_the_engine(self):
        for text in ("", "[]", "{}", '{"files": 3}', '{"files": [1, {"path": "engine/other.exe"}]}'):
            with self.subTest(text):
                self.manifest(text)
                self.assertEqual(gui.check_engine(self.exe, self.base), "engine_changed")


if __name__ == "__main__":
    unittest.main()
