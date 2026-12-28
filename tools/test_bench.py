#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of tools/bench.py against a simulated Vita. They need no device, emulator or SDK."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

import bench
import playbook
import psp_cadence

TAI = b"*KERNEL\nur0:tai/some.skprx\n*main\nur0:tai/other.suprx\n"


class Gameplay(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.commands, self.timeline = [], []
        self.book = {"game": "test game", "steps": [
            {"checkpoint": "ready", "expect": "Ready", "not_before_ms": 1000, "timeout_ms": 500},
            {"ms": 10000, "target": "left-stick", "axes": [128, 255], "window": "moving"},
            {"checkpoint": "end", "expect": "Motion observed"},
        ]}

    def sleep(self, seconds):
        self.now += round(seconds * 1e9)

    def device(self, *args):
        self.commands.append(args)
        if args[0] == "timed-input":
            self.sleep(args[1] / 1000)

    def run_book(self, observe, device=None):
        return playbook.execute(self.book, "TEST00001", device or self.device, observe, self.timeline.append,
                                lambda: "collected", clock=lambda: self.now, sleep=self.sleep)

    def test_timestamps_and_observation_outside_input_window(self):
        replies = iter([None, "pass", "pass"])
        self.assertEqual(self.run_book(lambda name: next(replies)), "collected")
        actions = {e["event"]: e["elapsed_ns"] for e in self.timeline if e.get("window") == "moving"}
        self.assertEqual(actions, {"action-start": 1_250_000_000, "action-end": 11_250_000_000})
        self.assertEqual(self.commands, [("launch", "TEST00001", "--no-unlock"),
                                         ("timed-input", 10000, "left-stick", 128, 255),
                                         ("release", "all"), ("quit", "TEST00001")])

    def test_checkpoint_rejection_never_sends_input(self):
        with self.assertRaisesRegex(playbook.PlaybookError, "checkpoint rejected: ready"):
            self.run_book(lambda name: "fail")
        self.assertEqual([cmd[0] for cmd in self.commands], ["launch", "release", "quit"])

    def test_timeout_is_bounded_even_if_evidence_arrives_at_deadline(self):
        with self.assertRaises(playbook.PlaybookError) as caught:
            self.run_book(lambda name: "pass" if self.now == 1_500_000_000 else None)
        self.assertEqual(caught.exception.code, 3)
        self.assertEqual(self.now, 1_500_000_000)
        self.assertEqual([cmd[0] for cmd in self.commands], ["launch", "release", "quit"])

    def test_uncertain_input_delivery_is_not_retried_and_always_released(self):
        def disconnected(*args):
            self.device(*args)
            if args[0] == "timed-input":
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.run_book(lambda name: "pass", disconnected)
        self.assertEqual([cmd[0] for cmd in self.commands], ["launch", "timed-input", "release", "quit"])

    def test_invalid_last_step_prevents_any_launch(self):
        self.book["steps"].insert(-1, {"ms": 100, "target": "left-stick"})
        with self.assertRaises(playbook.PlaybookError):
            self.run_book(lambda name: "pass")
        self.assertEqual(self.commands, [])

    def test_playbooks_have_one_ten_second_primary_input(self):
        for name, window in (("chains-of-olympus", "moving-gameplay"), ("underground-rivals", "driving"),
                             ("daxter", "moving-gameplay"), ("medal-of-honor-heroes", "running")):
            source = bench.ROOT / "playbooks" / f"{name}.json"
            steps = playbook.validate(json.loads(source.read_text(encoding="utf-8")))["steps"]
            self.assertEqual([(s["window"], s["ms"]) for s in steps if s.get("ms") == 10000 and "target" in s],
                              [(window, 10000)])

    def test_attached_trial_only_releases_and_records_visual_evidence(self):
        self.book["steps"][-1]["after_action_ms"] = 8500
        playbook.execute(self.book, "TEST00001", self.device,
                         lambda name: {"result": "pass", "evidence": f"observed {name}"},
                         self.timeline.append, clock=lambda: self.now, sleep=self.sleep, attach=True)
        self.assertEqual(self.commands, [("timed-input", 10000, "left-stick", 128, 255), ("release", "all")])
        last = self.timeline[-2]
        self.assertEqual((last["evidence"], last["elapsed_ns"]), ("observed end", 19_500_000_000))

    def test_supervised_observation_never_reuses_previous_reply(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            gate = Event()
            observer = playbook.SupervisedObserver(path, lambda _: None,
                read=lambda: (gate.wait(2), "pass Load Game highlighted")[1])
            observer.request({"event": "checkpoint-request", "name": "ready", "expect": "Menu"})
            self.assertIsNone(observer.observe("ready"))
            gate.set()
            reply = observer.replies.get(timeout=2)
            observer.replies.put(reply)
            evidence = observer.observe("ready")["evidence"]
            self.assertEqual(evidence, "Load Game highlighted")
            self.assertEqual(playbook.observed(path, "ready", details=True)["evidence"], evidence)
            self.assertIsNone(observer.observe("end"))

    def test_compare_rejects_functional_only_or_incompatible_live_trials(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(bench, "LOCAL", Path(temp)):
            trials = [Path(temp) / "gameplay" / f"trial-{s}" for s in "ab"]
            args = type("Args", (), {"before": trials[0].name, "after": trials[1].name})
            complete = {key: key for key in ("game", "sfo_sha256", "playbook_sha256", "mode", "launch_path", "service")}
            complete.update(ok=True, checkpoints_verified=True, recording_sha256="test")
            for path, obj in zip(trials, (complete, {**complete, "recording_sha256": None})):
                path.mkdir(parents=True)
                (path / "result.json").write_text(json.dumps(obj), encoding="utf-8")
            with self.assertRaisesRegex(bench.Failure, "valid recorder export"):
                bench.gameplay_compare(args)
            (trials[1] / "result.json").write_text(json.dumps({**complete, "game": "different"}), encoding="utf-8")
            with self.assertRaisesRegex(bench.Failure, "conditions differ"):
                bench.gameplay_compare(args)


class Cadence(unittest.TestCase):
    def trace(self):
        return ["pc1\tstart\ttoken\ty", *[
            f"pc1\ts\t{16667*i}\t{(0xfffffffe+i)&0xffffffff}\t{-1 if not i else int(i % 2 == 0)}\t80"
            for i in range(600)], f"pc1\tend\t600\t{16667*600}\t598\t0"]

    def test_repeat_and_change_counts_are_not_refresh_rate(self):
        report = psp_cadence.summarize("\n".join(self.trace()), "token", "y")
        self.assertEqual((report["samples"], report["changes"], report["same_sampled_pixels"]), (600, 299, 300))
        self.assertAlmostEqual(report["observed_picture_changes_per_s"], 29.8994, places=4)
        self.assertAlmostEqual(report["picture_interval_ms"]["p95"], 33.334)

    def test_rejects_missing_stale_short_and_invalid_samples(self):
        lines = self.trace()
        for bad in (lines[:-1], lines[:2] + lines[3:], [*lines[:-1], "pc1\tend\t600\t1\t598\t0"],
                    lines[:20] + ["pc1\ts\t0\t1\t9\t80"] + lines[21:]):
            with self.assertRaises(ValueError):
                psp_cadence.summarize("\n".join(bad), "token", "y")
        with self.assertRaisesRegex(ValueError, "stale"):
            psp_cadence.summarize("\n".join(lines), "different", "y")


class FakeVita:
    """The few vitactl operations a session uses, on a dictionary. Can fail at any change."""

    def __init__(self, files, fail_at=None):
        self.files, self.fail_at, self.changes = dict(files), fail_at, 0

    def __call__(self, command, *args, check=True, live=False):
        args = [str(a) for a in args]
        if command in ("upload", "delete"):
            self.changes += 1
            if self.changes == self.fail_at:
                raise bench.Failure("connection lost")
            path = args[1] if command == "upload" else args[0]
            assert live, path
            if command == "upload":
                self.files[path] = Path(args[0]).read_bytes()
            else:
                self.files.pop(path, None)
        elif command == "ls":
            names = {p[len(args[0]) + 1:].split("/")[0] for p in self.files if p.startswith(args[0] + "/")}
            return {"ok": True, "entries": [{"name": n, "size": 0} for n in names]}
        elif command == "download":
            if args[0] not in self.files:
                return {"ok": False, "exit_code": 1, "error": "not there"}
            Path(args[1]).write_bytes(self.files[args[0]])
        return {"ok": True, "exit_code": 0}


class Session(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        local = Path(folder.name)
        for name in ("plugin.suprx", "EBOOT.PBP", "gebench_boot.prx"):
            (local / name).write_bytes(name.encode())
        saved = {n: getattr(bench, n) for n in ("LOCAL", "SESSION", "DEVICE", "PLUGIN", "vita", "vita_env")}
        self.addCleanup(lambda: [setattr(bench, n, v) for n, v in saved.items()])
        bench.LOCAL, bench.SESSION = local, local / "session.json"
        bench.DEVICE, bench.PLUGIN = local, local / "plugin.suprx"
        bench.vita_env = lambda reload=False: {}

    def use(self, files, fail_at=None):
        bench.vita = FakeVita(files, fail_at)
        return bench.vita

    def restore(self):
        with contextlib.redirect_stdout(io.StringIO()):
            bench.restore()

    def test_restores_after_an_interruption_at_any_step(self):
        for extra in ({}, {f"{bench.PLUGINS}/plugins.txt": b"game, ms0:/seplugins/a.prx, on\r\n"}):
            before = {bench.TAI: TAI, f"{bench.PLUGINS}/a.prx": b"a", **extra}
            vita = self.use(before)
            bench.install_live(bench.vita_env)
            steps = vita.changes
            self.assertIn(bench.TAI_BLOCK.encode(), vita.files[bench.TAI])
            vita.files[f"{bench.PLUGINS}/nativeres.prx"] = b"written by NativeRes"
            vita.files[bench.RECORDING] = b"gb1"
            self.restore()
            self.assertEqual(vita.files, before)
            for step in range(1, steps + 1):
                vita = self.use(before, step)
                with self.assertRaises(bench.Failure):
                    bench.install_live(bench.vita_env)
                self.restore()
                self.assertEqual(vita.files, before, f"step {step}")

    def test_restore_can_be_repeated_and_keeps_later_edits(self):
        vita = self.use({bench.TAI: TAI})
        bench.install_live(bench.vita_env)
        vita.files[bench.TAI] += b"*NEW00001\nur0:tai/new.suprx\n"
        vita.fail_at = vita.changes + 2
        with self.assertRaises(bench.Failure):
            self.restore()
        self.assertTrue(bench.SESSION.is_file())
        self.restore()
        self.assertFalse(bench.SESSION.is_file())
        self.assertEqual(vita.files, {bench.TAI: TAI + b"*NEW00001\nur0:tai/new.suprx\n"})

    def test_refuses_a_console_that_is_already_set_up(self):
        for extra in ({bench.TAI: TAI + b"ur0:tai/adrenaline-native-res.suprx\n"}, {"ux0:tai/config.txt": b""},
                      {f"{bench.PLUGINS}/EPIplugins.txt": b""}, {f"{bench.PLUGINS}/nativeres.prx": b""},
                      {"ux0:data/nativeres/config.txt": b""}):
            files = {bench.TAI: TAI, **extra}
            vita = self.use(files)
            with self.assertRaises(bench.Failure):
                bench.install_live(bench.vita_env)
            self.assertEqual((vita.files, vita.changes), (files, 0))
            self.assertFalse(bench.SESSION.is_file())


class Results(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        saved = {n: getattr(bench, n) for n in ("LOCAL", "RUNS", "SESSION", "ge", "short")}
        self.addCleanup(lambda: [setattr(bench, n, v) for n, v in saved.items()])
        bench.LOCAL = Path(folder.name)
        bench.RUNS, bench.SESSION = bench.LOCAL / "runs", bench.LOCAL / "session.json"

    def add(self, day, name, ok=True):
        path = bench.RUNS / f"202601{day:02}-120000-{name}"
        path.mkdir(parents=True)
        (path / "result.json").write_text(json.dumps({"ok": ok}))
        return path

    def test_cleanup_keeps_new_protected_and_foreign_things(self):
        good = [self.add(day, "live-heavy") for day in range(1, 6)]
        failed = [self.add(day, "live-heavy", ok=False) for day in range(11, 14)]
        other = self.add(1, "gxm-vita")
        real_games = [self.add(day, "games") for day in range(1, 6)]
        lost_games = [self.add(day, "games", ok=False) for day in range(11, 14)]
        mine = bench.RUNS / "notes"
        mine.mkdir()
        bench.keep_command(type("Args", (), {"run": good[0].name}))
        backups = [bench.LOCAL / f"vita-backup/202601{day:02}-120000-x" for day in range(1, 9)]
        for path in backups:
            path.mkdir(parents=True)
        bench.SESSION.write_text(json.dumps({"backup": str(backups[0])}))
        bench.clean(2)
        left = [p for p in [*good, *failed, other, *real_games, *lost_games, mine, *backups] if p.is_dir()]
        self.assertEqual(left, [good[0], *good[3:], *failed[1:], other, *real_games, *lost_games[1:], mine, backups[0], *backups[3:]])

    def test_comparison_uses_the_platform_tolerance_and_reports_regressions(self):
        args = type("Args", (), {"percent": None})
        for platform, percent in bench.TOLERANCE.items():
            runs = [self.add(day, f"gxm-{platform}") for day in (1, 2)]
            for path in runs:
                (path / "960x544.tsv").write_text(f"ge-bench\t1\nmeta\tplatform\t{platform}\n")
            args.before, args.after = (p.name for p in runs)
            used = []

            def gate(error):
                def run(command, *rest, check=True):
                    used.extend(rest[2:])
                    return subprocess.CompletedProcess([], bool(error), "", error)
                return run
            bench.ge = gate("")
            bench.short = str
            self.assertFalse(bench.compare(args)["regressed"])
            self.assertEqual(used, [percent])
            bench.ge = gate("ge-bench: 1 of 2 metrics regressed by more than 5%:\n  a: 1 -> 2 ms (+100%)\n")
            with self.assertRaises(bench.Failure) as caught:
                bench.compare(args)
            self.assertEqual(caught.exception.details["regressions"], {"960x544.tsv": ["a: 1 -> 2 ms (+100%)"]})


class CommandLine(unittest.TestCase):
    def call(self, *args, **env):
        done = subprocess.run([sys.executable, "-B", bench.__file__, *args], capture_output=True, text=True,
                              env={**bench.os.environ, **env})
        return done.returncode, json.loads(done.stdout)

    def test_one_json_object_and_not_run_without_targets(self):
        with tempfile.TemporaryDirectory() as empty:
            env = {"GE_VITA_COMPANION": empty, "GE_GXM": empty, "TMP": empty, "TEMP": empty, "TMPDIR": empty}
            code, result = self.call("doctor", **env)
            self.assertEqual((code, result["ok"]), (0, True))
            self.assertFalse(any(result["can_run"].values()))
            code, result = self.call("gxm", **env)
            self.assertEqual((code, result["exit_code"], result["ok"]), (4, 4, False))

    def test_measurements_exclude_each_other(self):
        with tempfile.TemporaryDirectory() as empty:
            saved, tempfile.tempdir = tempfile.tempdir, empty
            try:
                with bench.exclusive():
                    code, result = self.call("env", TMP=empty, TEMP=empty, TMPDIR=empty)
            finally:
                tempfile.tempdir = saved
            self.assertEqual((code, result["exit_code"]), (5, 5))


class Firmware(unittest.TestCase):
    def test_version_comes_from_the_module_header(self):
        data = bytearray(0x98)
        data[:4] = b"SCE\0"
        struct.pack_into("<Q", data, 0x38, 0x80)
        struct.pack_into("<Q", data, 0x90, 0x365 << 32)
        self.assertEqual(bench.firmware_version(bytes(data)), "3.65")
        for bad in (b"", b"SCE\0", bytes(data[:0x90]), bytes(0x98)):
            with self.assertRaises(bench.Failure):
                bench.firmware_version(bad)


@unittest.skipUnless(shutil.which("cc"), "no C compiler")
class SceneScanout(unittest.TestCase):
    """The real scene source on a simulated PSP display, with the draw times measured on a Vita."""
    SCENES = {"fps60": 10690, "fps30": 10690, "fps20": 10690, "mixed": 10690, "heavy": 30154}

    def lcd(self, directory, *flags):
        tests = Path(__file__).resolve().parents[1] / "tests/scanout"
        program = Path(directory) / "scanout"
        subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-int-to-pointer-cast", *flags,
                        f"-I{tests / 'psp'}", str(tests / "scanout.c"), "-lm", "-o", str(program)], check=True)
        results = {}
        for scene, draw_us in self.SCENES.items():
            run = subprocess.run([program, scene, str(draw_us)], capture_output=True, text=True, timeout=30)
            results[scene] = dict(word.split("=") for word in run.stdout.split())
            self.assertEqual(run.returncode, int(results[scene]["incomplete"] != "0"), run.stderr)
        return results

    def test_no_refresh_shows_a_half_drawn_frame(self):
        with tempfile.TemporaryDirectory() as directory:
            fixed, late = self.lcd(directory), self.lcd(directory, "-DFORCE_NEXTFRAME")
        for scene in self.SCENES:
            with self.subTest(scene):
                self.assertEqual(fixed[scene]["incomplete"], "0")
                self.assertNotEqual(late[scene]["incomplete"], "0")  # the model sees the fault
                self.assertEqual(fixed[scene]["fps"], late[scene]["fps"])


if __name__ == "__main__":
    unittest.main()
