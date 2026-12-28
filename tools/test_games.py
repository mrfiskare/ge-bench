#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of the unattended game trials against a simulated Vita that crashes, hangs and disappears."""
import contextlib
import hashlib
import io
import itertools
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import bench
import games

TAI = b"*KERNEL\nur0:tai/some.skprx\n*main\nur0:tai/other.suprx\n"
LIST = b"game, ms0:/seplugins/cheats.prx, on\r\n"
SIZE = 24, 14
BOOK = {"game": "test game", "steps": [
    {"checkpoint": "menu", "expect": "Menu", "not_before_ms": 5000},
    {"ms": 100, "target": "cross"},
    {"checkpoint": "playing", "expect": "Playing"},
    {"ms": 10000, "target": "cross", "window": "driving"},
    {"checkpoint": "moved", "expect": "It moved", "judge": "moved"},
]}
COLUMNS = ["settings", "photo", "music", "video", "game-column", "network"]
ENTRIES = ["other-game", "homebrew", "xmb-entry"]


def image(name):
    """A picture that depends on the whole name."""
    if name == "black":
        return bytes(SIZE[0] * SIZE[1] * 3)
    block = b"".join(hashlib.sha256(f"{name}{i}".encode()).digest() for i in range(40))
    return block[:SIZE[0] * SIZE[1] * 3]


class Error(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


class Vita:
    """The console, Adrenaline, its XMB, one game, the guard and the recorder, on a clock of its own."""

    def __init__(self):
        self.now = 0.0
        self.files = {games.TAI: TAI, games.PLUGIN_LIST: LIST}
        self.app = self.screen = None
        self.dead_until = 0
        self.commands, self.restarts = [], 0
        # What goes wrong. `faults` maps a screen to a fault that happens once when it is reached.
        self.faults, self.fault_always, self.plugin_loads, self.closes = {}, {}, True, True
        self.guard_resets, self.pc_restarts = True, True
        self.rate, self.recorder_error, self.input_delay = 30, False, 0.0

    # Time and the programs on the Vita.

    def clock(self):
        return self.now

    def sleep(self, seconds):
        end = self.now + seconds
        while self.now < end:
            self.now = min(end, self.now + 0.25)
            self.tick()

    def tick(self):
        if self.app and self.deadline and self.now >= self.deadline and self.guard_resets:
            self.boot()
        if self.alive() and self.app and self.app != "hung":
            self.guard()
            self.recorder()

    def alive(self):
        return self.now >= self.dead_until

    def boot(self):
        self.app = self.screen = None
        self.deadline = 0
        self.dead_until = self.now + 40
        self.restarts += 1

    def freeze(self):
        self.dead_until = float("inf")

    deadline = loads = 0
    states_work, state_error = True, False

    def show(self, screen):
        self.screen = screen
        fault = self.fault_always.get((screen, self.plugin())) or self.faults.pop(screen, None)
        if fault == "freeze":
            self.freeze()
        elif fault == "crash":
            self.app = None
        elif fault == "hang":
            self.app = "hung"
        elif fault == "black":
            self.screen = "black"
        elif fault:
            self.screen = fault

    def plugin(self):
        return games.SUPRX.encode() in self.loaded

    loaded = b""
    copies = 1

    def launch(self):
        self.loaded = self.files[games.TAI]
        assert games.GUARD in self.files and games.GUARD.encode() in self.loaded
        self.app, self.deadline, self.obeyed, self.pending = "running", 0, set(), []
        self.column, self.entry = 3, 0
        self.files.pop(f"{games.GUARD_DIR}/arm", None)
        self.files.pop(f"{games.GUARD_DIR}/request", None)
        self.files[f"{games.GUARD_DIR}/state"] = b"gg1\tstarted\n"
        if self.plugin() and self.plugin_loads:
            self.files[f"{games.NATIVERES}/log.txt"] = (
                b"PSP side running\n1.0 OK: ge-gxm capture frames=1200 accepted=1100 rejected=100: list context 90, no draws 10\n"
                b"1.0 OK: ge-gxm renderer asked=900 drawn=700 failed=0 not_shown=0 last_failure: rc=0\n")
            self.files[games.PSP_SIDE] = b"psp"
            if b"nativeres.prx" not in self.files.get(games.PLUGIN_LIST, b""):
                self.files[games.PLUGIN_LIST] = self.files.get(games.PLUGIN_LIST, b"") + \
                    b"# NativeRes capture plugin, every PSP game (added by nativeres.suprx)\r\n" \
                    b"game, ms0:/seplugins/nativeres.prx, on\r\n"
        self.show("ready")
        if self.app is None:  # an error message instead of Adrenaline
            del self.files[f"{games.GUARD_DIR}/state"]

    def guard(self):
        later = []
        for at, action in self.pending:
            action() if self.now >= at else later.append((at, action))
        self.pending = later
        for name in ("arm", "request"):
            text = self.files.get(f"{games.GUARD_DIR}/{name}", b"").decode()
            found = re.fullmatch(r"([0-9a-f]{16}) (\w+)\n", text)
            if not found or found[1] in self.obeyed:
                continue
            self.obeyed.add(found[1])
            if name == "arm":
                self.deadline = self.now + int(found[2]) if int(found[2]) else 0
            elif found[2][:4] in ("save", "load"):
                path, state = f"{games.STATES}/STATE{found[2][4:]}.BIN", f"{games.GUARD_DIR}/state"
                if self.state_error or (path in self.files) != (found[2][:4] == "load"):
                    self.files[state] = f"gg1\tfailed\t{found[1]}\t0xfffffffe\n".encode()
                    continue
                if found[2][:4] == "save":
                    self.files[path] = self.screen.encode()
                else:
                    self.loads += 1
                    self.show(self.files[path].decode() if self.states_work else "garbage")
                self.later(2, state, f"gg1\tdone\t{found[1]}\n".encode())
            elif found[2] in ("small", "full"):
                head = f"gg1\t{found[1]}\t{SIZE[0]}\t{SIZE[1]}\t{self.copies}\t".encode()
                self.files[f"{games.GUARD_DIR}/picture"] = head.ljust(63) + b"\n" + image(self.screen)
            else:
                self.files[f"{games.GUARD_DIR}/sample.tsv"] = f"gg1\tready\t{found[1]}\n".encode()
                every = round(60 / self.rate)
                rows = [f"s\t{4000000 + round(i * 1e6 / 59.94)}\t{self.rows(i, every):05x}\t74000000" for i in range(299)]
                text = "\n".join([f"gg1\tstart\t{found[1]}", *rows, f"end\t{len(rows)}", ""]).encode()
                self.later(9, f"{games.GUARD_DIR}/sample.tsv", text)

    torn = False

    def rows(self, i, every):
        """Which rows changed at this vblank. Torn: the lower half follows one vblank later."""
        if self.torn:
            return (0x000ff if i and i % every == 0 else 0) | (0x1ff00 if i > 1 and i % every == 1 else 0)
        return 0x1ffff if i and i % every == 0 else 0

    def later(self, seconds, path, data):
        self.pending.append((self.now + seconds, lambda: self.files.__setitem__(path, data)))

    def recorder(self):
        text = self.files.get(f"{games.NATIVERES}/bench.arm", b"").decode()
        found = re.fullmatch(r"([0-9a-f]{16}) 04000 (05000|20000)\n", text)
        if self.plugin() and found and found[1] not in self.obeyed and int(self.now) % 2 == 0:
            self.obeyed.add(found[1])
            self.files[f"{games.NATIVERES}/bench.tsv"] = f"armed\t{found[1]}\n".encode()
            rows = ["env\tcpu_mhz\t444\t444"] + [f"gb1\tgame\t{i * 33333}\t{i}" for i in range(150)]
            rows += [f"gb1\tseen\t{7000000 + i * 33333 + i % 3 * 1000}\t{i}" for i in range(150)]
            rows += [f"gb1\tnative\t{7050000 + i * 33333}\t{i}" for i in range(self.natives)] + [f"gb1\tfallback\t{i}\t{i}" for i in range(10)]
            rows.append("gb1\terror\t0\t0" if self.recorder_error else "gb1\tend\t0\t0")
            self.later(6 + int(found[2]) // 1000, f"{games.NATIVERES}/bench.tsv", "\n".join([*rows, ""]).encode())

    lost_presses = 0
    natives = 140

    def press(self, button, ms):
        if self.screen == "menu" and self.lost_presses:
            self.lost_presses -= 1
            return
        if ms == 10000:
            self.sleep(self.input_delay + 10)
            if self.screen == "playing":
                self.show("driven")
        elif self.screen in ("ready", *COLUMNS):
            if button in ("left", "right"):
                self.column = max(0, min(5, self.column + (1 if button == "right" else -1)))
                self.show(COLUMNS[self.column])
            elif self.column == 4 and button == "down":
                self.show("memory-stick")
        elif self.screen == "memory-stick" and button == "cross":
            self.show(ENTRIES[0])
        elif self.screen in ENTRIES:
            self.entry = min(2, self.entry + (button == "down"))
            self.show("menu" if button == "cross" else ENTRIES[self.entry])
        elif self.screen == "menu" and button == "cross":
            self.show("playing")

    # vitactl.

    def call(self, *args, timeout=None):
        self.commands.append(args[0])
        self.sleep(0.25)
        if not self.alive():
            self.sleep(5)
            raise Error(f"vitactl {args[0]}: not available", 4)
        name, rest = args[0], args[1:]
        if name == "ls":
            found = [path.rsplit("/", 1)[1] for path in self.files if path.startswith(rest[0] + "/")]
            if not found:
                raise Error(f"vitactl ls: Remote directory does not exist: {rest[0]}", 1)
            return {"entries": [{"name": n} for n in found]}
        if name == "download":
            if rest[0] not in self.files:
                raise Error(f"vitactl download: Remote file does not exist: {rest[0]}", 1)
            Path(rest[1]).write_bytes(self.files[rest[0]])
        elif name == "upload":
            if rest[1].startswith(games.GUARD_DIR) and not any(p.startswith(games.GUARD_DIR) for p in self.files):
                raise Error("vitactl upload: 550 no such directory", 1)
            assert rest[1] in games.WRITE_ROOTS, rest[1]
            self.files[rest[1]] = Path(rest[0]).read_bytes()
        elif name == "delete":
            assert rest[0] in games.WRITE_ROOTS, rest[0]
            self.files.pop(rest[0], None)
        elif name == "launch":
            self.launch()
        elif name == "timed-input":
            if self.app == "running":
                self.press(rest[1], rest[0])
            if not self.alive():
                raise Error("vitactl timed-input: timed out", 3)
        elif name == "quit":
            if self.closes:
                self.app, self.deadline = None, 0
        elif name == "reboot":
            if not self.pc_restarts:
                raise Error("vitactl reboot: refused", 1)
            self.boot()
            self.sleep(45)
        return {"ok": True}


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root, self.vita, self.said = Path(temp.name).resolve(), Vita(), []
        self.references = games.References(self.root / "references")
        for name in ("xmb/ready", "xmb/game-column", "xmb/memory-stick", "game/xmb-entry", "game/menu", "game/playing"):
            picture = (*SIZE, image(name.split("/")[1]))
            self.references.add(name, picture, picture)
        (self.root / "guard").write_bytes(b"guard")
        (self.root / "plugin").write_bytes(b"plugin")
        self.profiles = {"stock": {}, "fork": {"plugin": str(self.root / "plugin"), "recorder": True}}
        self.make_console()

    def make_console(self, auto_restart=False):
        self.console = games.Console(self.vita.call, self.root / "scratch", auto_restart=auto_restart,
                                     say=self.said.append, clock=self.vita.clock, sleep=self.vita.sleep)
        self.setup = games.Setup(self.console, self.root / "guard", lambda: {"firmware": "3.65"}, self.save_deployment)

    def save_deployment(self, deployment):
        self.deployment = deployment

    def trial(self, profile="stock", watcher=None, **options):
        self.runs = getattr(self, "runs", 0) + 1
        self.folder = self.root / f"trial-{self.runs}"
        return games.trial(self.console, watcher or games.Watcher(self.console, self.references, "game", self.folder),
                           BOOK, {}, self.profiles[profile], self.folder, **options)

    def prepared(self, profile="stock"):
        self.setup.begin(self.root / "backup")
        self.setup.use(self.profiles[profile].get("plugin"))


class Trials(Case):
    def test_stock_is_measured_and_closed(self):
        self.prepared()
        result = self.trial()
        self.assertEqual((result["outcome"], result["closed"]), ("passed", "closed"), result)
        self.assertAlmostEqual(result["measured"]["picture"]["changes_per_s"], 29.8, delta=0.3)
        self.assertNotIn("recorder", result["measured"])
        self.assertEqual((self.folder / "screen.png").read_bytes()[:4], b"\x89PNG")
        self.assertIsNone(self.vita.app)

    def test_a_picture_replaced_while_it_is_read_counts_once(self):
        self.prepared()
        self.vita.torn = True
        picture = self.trial()["measured"]["picture"]
        self.assertAlmostEqual(picture["changes_per_s"], 29.8, delta=0.3)
        self.assertGreater(picture["vblanks_with_any_change"], 290)
        self.assertEqual(picture["vblanks_with_partial_change"], picture["vblanks_with_any_change"])
        self.assertTrue((self.folder / "sample.tsv").is_file())

    def test_nativeres_adds_its_own_counts_and_reasons(self):
        self.prepared("fork")
        result = self.trial("fork")
        self.assertEqual(result["outcome"], "passed", result)
        recorder = result["measured"]["recorder"]
        self.assertEqual((recorder["game_fps"], recorder["native_fps"], recorder["fallback"]), (30, 28, 10))
        self.assertEqual(recorder["clocks_mhz"], {"cpu": [444, 444]})
        self.assertEqual(result["capture"]["reasons"], {"list context": 90, "no draws": 10})
        capture = result["capture"]
        self.assertEqual((capture["asked"], capture["drawn"], capture["rejected"]), (900, 700, 100))
        older = games.read_reasons("ge-gxm capture frames=9 accepted=9 rejected=0\nge-gxm renderer drawn=0 failed=0")
        self.assertEqual((older["drawn"], "asked" in older), (0, False))
        never = games.summarize([{"game": "g", "profile": "fork", "outcome": games.PASSED, "capture": older}])
        self.assertIn("**fork never drew a native frame:**", games.markdown(never))

    def test_launch_test_stops_at_the_first_screen(self):
        self.prepared()
        result = self.trial(launch_only=True)
        self.assertEqual((result["outcome"], result["reached"]), ("passed", "menu"))
        self.assertNotIn("measured", result)

    def test_every_failure_gets_its_own_name(self):
        self.prepared()
        for screen, fault, outcome, reached in (
                ("ready", "crash", "launch-error", "launch"),
                ("ready", "black", "blank-screen", "xmb/ready"),
                ("menu", "crash", "adrenaline-stopped", "game"),
                ("menu", "hang", "adrenaline-stopped", "game"),
                ("menu", "surprise", "wrong-screen", "game")):
            with self.subTest(fault=fault, screen=screen):
                self.vita.faults = {screen: fault}
                result = self.trial()
                self.assertEqual((result["outcome"], result["reached"], result["closed"]), (outcome, reached, "closed"))
                self.assertEqual(self.trial()["outcome"], "passed", "the next trial is not affected")

    def test_no_input_reaches_an_unknown_screen(self):
        self.prepared()
        self.vita.faults = {"menu": "surprise"}
        self.trial()
        last = len(self.vita.commands) - self.vita.commands[::-1].index("timed-input")
        self.assertGreater(len(self.vita.commands) - last, 20, "only looks and cleanup followed")
        self.assertTrue((self.folder / "failure.png").is_file())

    def test_a_lost_press_is_repeated_once_where_the_playbook_allows_it(self):
        self.prepared()
        self.vita.lost_presses = 1
        self.assertEqual(self.trial()["outcome"], "wrong-screen")
        steps = [dict(step) for step in BOOK["steps"]]
        steps[2]["again"] = {"target": "cross", "from": "menu"}
        with patch.dict(BOOK, steps=steps):
            self.vita.lost_presses = 1
            self.assertEqual(self.trial()["outcome"], "passed")
            self.assertIn("after a second press", (self.folder / "timeline.jsonl").read_text())
            self.vita.lost_presses = 2
            self.assertEqual(self.trial()["outcome"], "wrong-screen")
            steps[2]["again"] = {"target": "cross", "from": "moved"}
            with self.assertRaises(games.playbook.PlaybookError):
                games.playbook.validate(BOOK)

    def test_plugin_that_did_not_load_is_no_result(self):
        self.prepared("fork")
        self.vita.plugin_loads = False
        result = self.trial("fork", launch_only=True)
        self.assertEqual(result["outcome"], "plugin-missing")

    def test_late_press_and_lost_events_are_not_measurements(self):
        self.prepared("fork")
        self.vita.input_delay = 7
        late = self.trial("fork")
        self.assertRegex(late["error"], "too late")
        self.assertEqual(late["outcome"], "not-measured")
        self.vita.input_delay, self.vita.recorder_error = 0, True
        self.assertRegex(self.trial("fork")["error"], "lost events")

    def test_a_game_that_ignores_the_button_does_not_pass(self):
        self.prepared()
        self.vita.faults = {"driven": "playing"}
        self.assertRegex(self.trial()["error"], "checkpoint rejected: moved")


    def look(self, profile="fork", **options):
        self.folder = self.root / f"look-{len(list(self.root.glob('look-*')))}"
        begun = self.vita.now
        result = games.trial(self.console, games.Watcher(self.console, self.references, "game", self.folder), BOOK,
                             {"look_s": 90}, self.profiles[profile], self.folder, **options)
        return result, self.vita.now - begun, sorted(p.stem for p in self.folder.glob("*.png"))

    def test_a_look_keeps_full_pictures_and_still_measures(self):
        self.prepared("fork")
        result, seconds, pictures = self.look()
        self.assertEqual((result["outcome"], result["closed"]), ("passed", "closed"), result)
        self.assertIn("recorder", result["measured"])
        self.assertGreater(seconds, 90)
        self.assertLessEqual({"at-menu", "at-playing", "at-moved", "scene-01", "scene-04", "screen"}, set(pictures))
        self.assertNotIn("at-menu", [p.stem for p in self.root.glob("trial-*/*.png")])

    def test_a_picture_that_may_be_torn_is_noted(self):
        self.prepared("fork")
        self.vita.copies = 0
        self.assertEqual(self.look()[0]["outcome"], "passed")
        self.assertIn("picture-replaced-while-copied", (self.folder / "timeline.jsonl").read_text())

    def test_an_invalid_measurement_is_reported_after_the_look(self):
        self.prepared("fork")
        for fault, expected in ((("recorder_error", True), "lost events"), (("input_delay", 7), "too late")):
            with self.subTest(expected), patch.object(self.vita, *fault):
                result, seconds, pictures = self.look()
                self.assertEqual((result["outcome"], result["closed"]), ("not-measured", "closed"))
                self.assertRegex(result["error"], expected)
                self.assertGreater(seconds, 90)
                self.assertLessEqual({"scene-04", "failure"}, set(pictures))

    def test_a_crash_or_freeze_during_the_look_is_not_a_pass(self):
        self.prepared()
        self.vita.faults = {"driven": "crash"}
        self.assertEqual(self.look("stock")[0]["outcome"], "adrenaline-stopped")
        self.vita.faults = {"driven": "freeze"}
        with self.assertRaises(games.NeedsPerson):
            self.look("stock")

    def test_a_picture_that_does_not_come_does_not_end_the_look(self):
        self.prepared()
        real = self.console.picture
        self.console.picture = lambda size="small": real(size) if size == "small" or self.vita.screen != "menu" else \
            (_ for _ in ()).throw(games.GameError("no picture", 3))
        result, _, pictures = self.look("stock")
        self.assertEqual(result["outcome"], "passed", result)
        self.assertIn("at-menu", pictures, "the small picture takes its place")
        timeline = (self.folder / "timeline.jsonl").read_text()
        self.assertEqual(timeline.count('"no-picture"'), 1, "a full picture is not tried again and again")

    def test_the_age_of_native_pictures_and_a_still_scene(self):
        self.prepared("fork")
        folder = self.root / "still"
        result = games.trial(self.console, games.Watcher(self.console, self.references, "game", folder), BOOK,
                             {"still_s": 20}, self.profiles["fork"], folder)
        self.assertEqual(result["outcome"], "passed", result)
        self.assertEqual(result["measured"]["recorder"]["age_ms"], {"frames": 140, "p50": 50.0, "p95": 50.0, "p99": 50.0})
        self.assertEqual(result["still"]["recorder"]["native_fps"], 7.0, "140 pictures in 20 s")
        self.assertTrue((folder / "still-bench.tsv").is_file())
        old = "gb1\tgame\t1\t1\ngb1\tnative\t2\t1\ngb1\tend\t0\t0\n"
        self.assertEqual(games.read_recording(old)["age_ms"], {}, "a recorder without the second clock")

    def test_a_plugin_that_shows_nothing_of_its_own_has_not_passed(self):
        self.prepared("fork")
        self.vita.natives = 0
        self.assertEqual(self.trial("fork")["outcome"], "not-native")

    def test_a_log_that_is_being_written_is_read_again(self):
        self.prepared("fork")
        call, log = self.console.raw, f"{games.NATIVERES}/log.txt"
        for busy, outcome in ((3, "passed"), (99, "plugin-missing")):
            tries = []

            def writing(*args, timeout=None):
                if args[:2] == ("download", log):
                    tries.append(args)
                    if len(tries) <= busy:
                        raise Error("vitactl download: Downloaded 10 bytes but the Vita reported 20", 1)
                return call(*args, timeout=timeout)
            with self.subTest(busy=busy), patch.object(self.console, "raw", writing):
                self.assertEqual(self.trial("fork")["outcome"], outcome)
                self.assertLessEqual(len(tries), 6)

    def unknown(self, name):
        real = games.Watcher.looks
        return patch.object(games.Watcher, "looks", lambda watcher, screen: screen != name and real(watcher, screen))

    def test_a_look_at_an_unknown_screen_gives_no_input(self):
        self.prepared("fork")
        with self.unknown("game/playing"):
            result, seconds, pictures = self.look()
        self.assertEqual((result["outcome"], result["reached"], result["closed"]), ("wrong-screen", "menu", "closed"), result)
        self.assertLessEqual({"scene-01", "scene-04", "burst-01-5", "failure"}, set(pictures))
        self.assertNotIn('"ms": 10000', (self.folder / "timeline.jsonl").read_text())
        self.assertTrue((self.folder / "nativeres-log.txt").is_file())

    def test_only_a_look_goes_on_past_an_unknown_screen_and_only_where_allowed(self):
        self.prepared("fork")
        steps = [dict(step) for step in BOOK["steps"]]
        steps[2]["anyway"] = True
        with patch.dict(BOOK, steps=steps), self.unknown("game/playing"):
            result, _, _ = self.look()
            self.assertEqual((result["outcome"], result["unrecognized"]), ("unrecognized", ["playing"]), result)
            self.assertIn("recorder", result["measured"])
            self.assertEqual(self.trial("fork")["outcome"], "wrong-screen")
        steps[2]["anyway"] = 1
        with self.assertRaises(games.playbook.PlaybookError):
            games.playbook.validate({**BOOK, "steps": steps})

    def test_a_slow_answer_of_the_recorder_or_a_slow_picture_is_awaited(self):
        self.prepared()
        self.console.running = True
        self.vita.launch()
        for size, seconds, comes in (("full", 45, True), ("small", 45, False)):
            path = f"{games.GUARD_DIR}/picture"
            token = "0123456789abcdef"
            head = f"gg1\t{token}\t{SIZE[0]}\t{SIZE[1]}\t".encode().ljust(63) + b"\n" + image("menu")
            self.vita.files.pop(path, None)
            self.vita.later(seconds, path, head)
            with self.subTest(size), patch.object(self.console, "ask", lambda _: token):
                if comes:
                    self.assertEqual(self.console.picture(size)[2], image("menu"))
                else:
                    self.assertRaises(games.GameError, self.console.picture, size)
        path = f"{games.NATIVERES}/bench.tsv"
        self.vita.later(45, path, b"armed")
        games.Measurement(self.console, True).ready(path, "armed")


class Freezes(Case):
    def test_without_consent_a_freeze_waits_for_a_person(self):
        self.prepared()
        self.vita.faults = {"playing": "freeze"}
        with self.assertRaisesRegex(games.NeedsPerson, "power button") as caught:
            self.trial()
        self.assertEqual(caught.exception.details["trial"]["outcome"], "console-frozen")
        self.assertEqual(self.vita.restarts, 0)
        self.assertNotIn("reboot", self.vita.commands)
        self.assertNotIn(f"{games.GUARD_DIR}/arm", self.vita.files)

    def test_guard_restarts_a_vita_without_network(self):
        self.make_console(auto_restart=True)
        self.prepared()
        self.vita.faults = {"playing": "freeze"}
        result = self.trial()
        self.assertEqual((result["outcome"], result["closed"], self.vita.restarts),
                         ("console-frozen", "restarted by the guard", 1))
        self.assertEqual(self.trial()["outcome"], "passed")

    def test_total_freeze_needs_a_person_even_with_consent(self):
        self.make_console(auto_restart=True)
        self.prepared()
        self.vita.faults, self.vita.guard_resets = {"playing": "freeze"}, False
        with self.assertRaises(games.NeedsPerson):
            self.trial()

    def test_adrenaline_that_does_not_close(self):
        self.prepared()
        self.vita.closes = False
        with self.assertRaises(games.NeedsPerson):
            self.trial()
        self.make_console(auto_restart=True)
        result = self.trial()
        self.assertEqual((result["outcome"], result["closed"]), ("did-not-close", "restarted from the PC"))
        self.vita.pc_restarts = False
        with self.assertRaises(games.NeedsPerson):
            self.trial()

    def test_no_restart_during_a_long_healthy_trial(self):
        self.make_console(auto_restart=True)
        self.prepared()
        for _ in range(3):
            self.assertEqual(self.trial()["outcome"], "passed")
        self.vita.sleep(1000)
        self.assertEqual(self.vita.restarts, 0)

    def test_closing_before_adrenaline_ever_ran(self):
        self.prepared()
        self.assertEqual(self.console.close(), "closed")

    def test_short_loss_of_wifi_is_survived(self):
        self.prepared()
        call, dropped = self.vita.call, []

        def flaky(*args, timeout=None):
            if args[0] == "download" and len(dropped) < 2:
                dropped.append(args)
                raise Error("connection reset", 4)
            return call(*args, timeout=timeout)
        self.console.raw = flaky
        self.assertEqual(self.trial()["outcome"], "passed")


class SaveStates(Case):
    def setUp(self):
        super().setUp()
        self.vita.files[f"{games.STATES}/STATE90.BIN"] = b"the owner's own"
        self.slot = None
        self.prepared()

    def run_one(self):
        def note(slot):
            self.slot = slot
        return self.trial(shortcut=games.Shortcut(lambda: self.setup.free_slot(self.deployment), note, self.slot))

    def test_later_runs_start_at_the_scene(self):
        first = self.run_one()
        presses = self.vita.commands.count("timed-input")
        second = self.run_one()
        self.assertEqual([(r["outcome"], r["start"]) for r in (first, second)],
                         [("passed", "menus"), ("passed", "savestate")])
        self.assertEqual(self.vita.commands.count("timed-input") - presses, 1, "only the measured press")
        self.assertLess(second["seconds"], first["seconds"])
        self.assertEqual(self.slot, 91)
        self.setup.end(self.deployment)
        self.assertEqual({p: d for p, d in self.vita.files.items() if p.startswith(games.STATES)},
                         {f"{games.STATES}/STATE90.BIN": b"the owner's own"})

    def test_a_press_repeated_on_a_skipped_screen_is_left_out(self):
        steps = [dict(step) for step in BOOK["steps"]]
        steps[2]["again"] = {"target": "cross", "from": "menu"}
        with patch.dict(BOOK, steps=steps):
            self.assertEqual([self.run_one()["start"], self.run_one()["outcome"]], ["menus", "passed"])
        self.assertIn("again", steps[2], "the route itself stays as it is")
        for path in (Path(__file__).resolve().parents[1] / "playbooks").glob("*.json"):
            with self.subTest(path.stem):
                games.playbook.validate(games.from_scene(json.loads(path.read_text())))

    def test_bad_state_is_reported_and_the_menus_are_used_again(self):
        self.run_one()
        self.vita.states_work = False
        self.assertEqual((self.run_one()["outcome"], self.slot), ("wrong-screen", "failed"))
        third = self.run_one()
        self.assertEqual((third["outcome"], third["start"], self.vita.loads), ("passed", "menus", 1))

    def test_failed_save_does_not_spoil_the_run(self):
        self.vita.state_error = True
        result = self.run_one()
        self.assertEqual((result["outcome"], self.slot), ("passed", "failed"))
        self.assertIn("did not save", result["savestate_error"])

    def test_freeze_while_loading_is_not_tried_again(self):
        self.make_console(auto_restart=True)
        self.run_one()
        self.vita.faults = {"playing": "freeze"}
        self.assertEqual((self.run_one()["outcome"], self.slot), ("console-frozen", "failed"))


class Installing(Case):
    def test_everything_is_removed_again(self):
        before = dict(self.vita.files)
        self.prepared("fork")
        self.trial("fork")
        self.setup.use(None)
        self.assertNotIn(games.SUPRX.encode(), self.vita.files[games.TAI])
        self.assertEqual(self.vita.files[games.PLUGIN_LIST], LIST)
        self.setup.end(self.deployment)
        self.assertEqual(self.vita.files, before)

    def test_recorded_frames_are_moved_to_the_pc(self):
        self.prepared("fork")
        self.profiles["fork"]["frames"] = True
        first, last = games.FRAMES[0], games.FRAMES[-1]
        self.vita.files.update({first: b"one", last: b"two", f"{games.NATIVERES}/config.txt": b"theirs"})
        self.assertEqual(self.trial("fork")["frames"], 2)
        self.assertEqual((self.folder / "frames" / "ge-frame-00.bin").read_bytes(), b"one")
        self.assertFalse({first, last} & set(self.vita.files))
        self.vita.files[first] = b"left behind"
        self.setup.end(self.deployment)
        self.assertNotIn(first, self.vita.files)
        self.assertEqual(self.vita.files[f"{games.NATIVERES}/config.txt"], b"theirs")
        self.vita.files[first] = b"from someone else"
        with self.assertRaisesRegex(games.GameError, "recorded frames"):
            self.setup.begin(self.root / "again")
        self.assertIn(first, self.vita.files)

    def test_changes_made_by_others_survive(self):
        self.prepared("fork")
        self.trial("fork")
        self.vita.files[games.TAI] += b"*NEWAPP\nur0:tai/new.suprx\n"
        self.vita.files[games.PLUGIN_LIST] = b"game, ms0:/seplugins/new.prx, on\n" + self.vita.files[games.PLUGIN_LIST]
        self.setup.end(self.deployment)
        self.assertEqual(self.vita.files[games.TAI], TAI + b"*NEWAPP\nur0:tai/new.suprx\n")
        self.assertEqual(self.vita.files[games.PLUGIN_LIST], b"game, ms0:/seplugins/new.prx, on\n" + LIST)

    def test_refuses_a_vita_that_is_not_stock(self):
        for path, data in ((games.PSP_SIDE, b"x"), (games.SUPRX, b"x"), ("ux0:tai/config.txt", TAI),
                           (games.PLUGIN_LIST, b"game, ms0:/seplugins/nativeres.prx, on\n")):
            with self.subTest(path=path):
                files = dict(self.vita.files)
                self.vita.files[path] = data
                with self.assertRaises(games.GameError):
                    self.setup.begin(self.root / "backup")
                self.assertNotIn("upload", self.vita.commands)
                self.vita.files = files


class Sessions(Case):
    def test_a_session_continues_after_the_power_button(self):
        self.setup.begin(self.root / "backup")
        state = {"plan": games.order(["game"], ["stock", "fork"], 2), "results": []}
        self.assertEqual([p["profile"] for p in state["plan"]], ["stock", "fork", "fork", "stock"])
        self.vita.fault_always = {("ready", True): "freeze"}

        def go():
            saved = json.loads(json.dumps(state))  # as if the program had been started again
            state.update(saved)
            return games.session(state, lambda: None, lambda item: self.trial(item["profile"]),
                                 lambda name: self.setup.use(self.profiles[name].get("plugin")))
        for done in (2, 3):
            with self.assertRaises(games.NeedsPerson):
                go()
            self.assertEqual(len(state["results"]), done)
            self.vita.boot()
            self.vita.sleep(60)
        results = go()
        self.assertEqual([r["outcome"] for r in results], ["passed", "console-frozen", "console-frozen", "passed"])

    def test_a_setup_that_keeps_freezing_is_skipped(self):
        self.make_console(auto_restart=True)
        self.setup.begin(self.root / "backup")
        self.vita.fault_always = {("menu", True): "freeze"}
        state = {"plan": games.order(["game"], ["fork"], 4), "results": []}
        results = games.session(state, lambda: None, lambda item: self.trial(item["profile"]),
                                lambda name: self.setup.use(self.profiles[name].get("plugin")))
        self.assertEqual([r["outcome"] for r in results], ["console-frozen"] * 2 + ["skipped"] * 2)

    def test_report_compares_with_stock_and_keeps_failures(self):
        def run(profile, rate, **more):
            return {"game": "g", "profile": profile, "outcome": "passed",
                    "measured": {"picture": {"changes_per_s": rate, "interval_ms": {"p95": 40}}, **more}}
        recorder = {"game_fps": 30, "native_fps": 28, "native": 140, "repeat": 0, "fallback": 10}
        summary = games.summarize([run("stock", 30), run("stock", 32), run("fork", 24.8, recorder=recorder),
                                   {"game": "g", "profile": "fork", "outcome": "blank-screen"}])
        fork = summary["g"]["fork"]
        self.assertEqual((fork["passed"], fork["runs"], fork["percent_vs_stock"]), (1, 2, -20.0))
        text = games.markdown(summary)
        self.assertIn("| fork | 1 of 2 | 24.80 (24.80 to 24.80) | -20.0% | 40.0 | 140 / 0 / 10 | 1 blank-screen |", text)


class Pictures(Case):
    def test_partial_and_old_pictures_are_not_used(self):
        data = b"gg1\t0123456789abcdef\t24\t14\t".ljust(63) + b"\n" + image("menu")
        self.assertEqual(games.parse_picture(data, "0123456789abcdef"), (24, 14, image("menu")))
        self.assertIsNone(games.parse_picture(data[:-1], "0123456789abcdef"))
        self.assertIsNone(games.parse_picture(data, "f" * 16))

    def test_the_guard_says_whether_a_picture_was_replaced_while_it_was_copied(self):
        for copies, replaced in (("", False), ("0\t", True), ("6\t", False)):  # guards before this one said nothing
            data = f"gg1\t0123456789abcdef\t24\t14\t{copies}".encode().ljust(63) + b"\n" + image("menu")
            with self.subTest(copies):
                self.assertEqual(games.parse_picture(data, "0123456789abcdef"), (24, 14, image("menu")))
                self.assertEqual(games.replaced(data), replaced)

    def test_screens_that_look_alike_need_a_region(self):
        one = bytearray(image("list"))
        other = bytearray(one)
        for y in range(4):  # only the highlight in the corner differs
            for i in range(y * 72, y * 72 + 12):
                other[i] = 255 - other[i] if abs(255 - 2 * other[i]) > 60 else (other[i] + 128) % 256
        one, other = (24, 14, bytes(one)), (24, 14, bytes(other))
        self.references.add("game/first", one, one, tolerance=0.1)
        with self.assertRaisesRegex(games.GameError, "choose a region"):
            self.references.add("game/second", other, other, tolerance=0.1)
        self.references.add("game/second", other, other, [0, 0, 4 / 24, 4 / 14], 0.1)
        self.assertTrue(self.references.matches("game/second", other))
        self.assertFalse(self.references.matches("game/second", one))

    @staticmethod
    def menu(selected, behind, thin=False):
        """A made-up menu of three words. The selected one is white, the others grey, over a busy background."""
        width, height = 240, 136
        rgb = bytearray((x * 7 + y * 3) % 90 + behind for y in range(height) for x in range(width) for _ in range(3))
        for line, columns in enumerate(((0, 1, 2, 5, 6, 9, 12, 13), (0, 3, 4, 5, 8, 10, 11, 14), (1, 2, 4, 7, 8, 9, 13, 15))):
            for column in columns:
                for y in range(20 + 12 * line, 28 + 12 * line):
                    for x in range(20 + 4 * column, 22 + 4 * column):
                        if not (thin and y == 20 + 12 * line):  # natively drawn letters are a little sharper
                            rgb[(y * width + x) * 3:(y * width + x) * 3 + 3] = bytes([235 if line == selected else 140] * 3)
        return width, height, bytes(rgb)

    LINE = [[[18 / 240, (19 + 12 * line) / 136, 70 / 240, 11 / 136]] for line in range(3)]

    def test_white_letters_recognize_a_line_over_any_background(self):
        for line in range(3):
            self.references.add(f"menus/line-{line}", self.menu(line, 0), self.menu(line, 0), lines=self.LINE[line])
        for behind in (0, 40, 70):
            for thin in (False, True):
                for line in range(3):
                    shown = self.menu(line, behind, thin)
                    found = [i for i in range(3) if self.references.matches(f"menus/line-{i}", shown, self.LINE[i])]
                    self.assertEqual(found, [line], (behind, thin))
        self.assertFalse(self.references.matches("menus/line-0", self.menu(0, 70)), "the old check does not know it")
        flash = (240, 136, b"\xff" * (240 * 136 * 3))
        black = (240, 136, bytes(240 * 136 * 3))
        for other in (flash, black, (24, 14, image("menu"))):
            self.assertFalse(self.references.matches("menus/line-0", other, self.LINE[0]))
        both = [*self.LINE[0], *self.LINE[1]]
        self.assertFalse(self.references.matches("menus/line-0", self.menu(0, 0), both), "every region has to match")

    def test_learning_a_line_needs_its_letters(self):
        self.references.add("menus/one", self.menu(0, 0), self.menu(0, 0), lines=self.LINE[0])
        with self.assertRaisesRegex(games.GameError, "no white letters"):
            self.references.add("menus/two", self.menu(0, 0), self.menu(0, 0), lines=self.LINE[1])
        with self.assertRaisesRegex(games.GameError, "looks like menus/one"):
            self.references.add("menus/two", self.menu(0, 60), self.menu(0, 60), lines=self.LINE[0])
        self.references.add("menus/two", self.menu(1, 0), self.menu(1, 0), lines=self.LINE[1])

    def test_the_playbook_says_where_the_letters_are(self):
        steps = [dict(step) for step in BOOK["steps"]]
        steps[0]["letters"] = self.LINE[0]
        self.references.add("game/menu", self.menu(0, 0), self.menu(0, 0))
        self.prepared()
        real = self.console.picture
        self.console.picture = lambda size="small": self.menu(0, 70, True) if self.vita.screen == "menu" else real(size)
        self.assertEqual(self.trial()["outcome"], "wrong-screen")
        with patch.dict(BOOK, steps=steps):
            self.assertEqual(self.trial()["outcome"], "passed")
        for wrong in ([], [0, 0, 1, 1], [[0, 0, 1]], [[0, 0, 0, 1]], [[0.5, 0, 0.6, 1]], [[0, 0, True, 1]], self.LINE[0] * 5):
            steps[0]["letters"] = wrong
            with self.subTest(wrong), self.assertRaises(games.playbook.PlaybookError):
                games.playbook.validate({**BOOK, "steps": steps})
        for path in (Path(__file__).resolve().parents[1] / "playbooks").glob("*.json"):
            games.playbook.validate(json.loads(path.read_text(encoding="utf-8")))

    def test_xmb_opens_on_a_screen_it_also_looks_for(self):
        references = games.References(self.root / "new")
        shown = (24, 14, image("game-column"))
        references.add("xmb/ready", shown, shown)
        references.add("xmb/game-column", shown, shown)
        with self.assertRaisesRegex(games.GameError, "same_as"):
            references.add("xmb/memory-stick", shown, shown)
        references.add("xmb/memory-stick", shown, shown, same_as=["xmb/game-column"])
        self.assertTrue(references.matches("xmb/memory-stick", shown))

    def test_the_saved_picture_is_the_one_that_was_shown(self):
        full = (480, 272, bytes(v for y in range(272) for x in range(480) for v in (x % 256, y % 256, 7)))
        small = games.shrink(full)
        self.assertEqual((small[:2], len(small[2])), ((240, 136), 240 * 136 * 3))
        self.assertEqual(small[2][(5 * 240 + 9) * 3:][:3], bytes((18, 10, 7)))
        asked = []

        class Screen:
            def picture(self, size="small"):
                asked.append(size)
                return full

            def wait(self, look, *_):
                return {"result": "pass"}
        (self.root / "shown").mkdir()
        games.Teacher(Screen(), self.references, "game", self.root / "shown", say=lambda _: None).show("game/new", "?")
        self.assertEqual((asked, self.references.of("game/new")[0][0]), (["full"], small))

    def test_teaching_once_lets_the_next_run_go_alone(self):
        self.references = games.References(self.root / "new")
        self.prepared()
        right = {"xmb-ready": "ready", "xmb-game-column": "game-column", "xmb-memory-stick": "memory-stick",
                 "game-xmb-entry": "xmb-entry", "game-menu": "menu", "game-playing": "playing"}

        def person(text):
            path = re.search(r"answer in (\S+?),", text)
            if path:
                name = Path(path[1]).stem[4:]
                there = self.vita.screen == right[name]
                Path(path[1]).write_text(json.dumps({"result": "pass" if there else "next", "evidence": "seen"}))
        teacher = games.Teacher(self.console, self.references, "game", self.root / "trial-1", say=person)
        self.assertEqual(self.trial(watcher=teacher)["outcome"], "passed")
        self.assertEqual(self.trial()["outcome"], "passed")


class CommandLine(Case):
    """bench.py's side of it, down to the vitactl commands."""

    def setUp(self):
        super().setUp()
        device = self.root / "device"
        device.mkdir()
        for name in ("gebench_guard.suprx", "envprobe.vpk"):
            (device / name).write_bytes(b"x")
        (self.root / "games.json").write_text(json.dumps(
            {"profiles": self.profiles, "games": {"game": {}}}))
        (self.root / "game.json").write_text(json.dumps(BOOK))
        run = self.vita.call

        def vita(*args, timeout=None, check=True, live=False, config=None):
            try:
                return run(*args, timeout=timeout) | ({"response": "vitacompanion 1.12"} if args[0] == "version" else {})
            except Error as error:
                raise bench.Failure(str(error), error.code) from error
        real, numbers = games.Console, itertools.count(1)

        def new_run(name):  # these sessions take less than a second
            path = self.root / "runs" / f"20260101-{next(numbers):06}-{name}"
            path.mkdir(parents=True)
            return path
        for target, value in (
                ("LOCAL", self.root), ("RUNS", self.root / "runs"), ("DEVICE", device), ("ROOT", self.root),
                ("SESSION", self.root / "live-session.json"), ("GAMES_STATE", self.root / "games-session.json"),
                ("GAMES_CONFIG", self.root / "games.json"),
                ("GAMES_KEPT", self.root / "games-savestates.json"), ("vita", vita), ("new_run", new_run),
                ("vita_env", lambda reload=False: {"firmware": "3.65"}),
                ("game_books", lambda: {"game": self.root / "game.json"})):
            mock = patch.object(bench, target, value)
            mock.start()
            self.addCleanup(mock.stop)
        # Its own lock: the real one belongs to whoever is measuring on this computer right now.
        mock = patch.object(bench.tempfile, "gettempdir", lambda: str(self.root))
        mock.start()
        self.addCleanup(mock.stop)
        mock = patch.object(games, "Console", lambda *a, **k: real(*a, **k, clock=self.vita.clock, sleep=self.vita.sleep))
        mock.start()
        self.addCleanup(mock.stop)

    def bench(self, *args):
        out = io.StringIO()
        with patch("sys.argv", ["bench.py", *args]), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = bench.main()
        return code, json.loads(out.getvalue())

    def test_whole_measurement(self):
        before = dict(self.vita.files)
        self.assertTrue(self.bench("games-check")[1]["ready"])
        code, result = self.bench("games", "--runs", "2")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["summary"]["game"]["fork"]["native"], 140)
        self.assertEqual(result["summary"]["game"]["stock"]["passed"], 2)
        self.assertEqual([r["start"] for r in json.loads(
            (self.root / "runs" / result["run"] / "result.json").read_text())["trials"]],
            ["menus", "menus", "savestate", "savestate"])
        self.assertTrue((self.root / result["report"]).is_file())
        states = {p for p in self.vita.files if p.startswith(games.STATES)}
        self.assertEqual(len(states), 2, "one for each setup stays")
        self.assertEqual({p: d for p, d in self.vita.files.items() if p not in states}, before)
        self.assertFalse(bench.GAMES_STATE.exists())

    def starts(self, *args):
        result = self.bench("games", "--runs", "1", *args)[1]
        saved = json.loads((self.root / "runs" / result["run"] / "result.json").read_text())
        return {r["profile"]: (r["start"], r["outcome"]) for r in saved["trials"]}

    def test_save_states_are_kept_for_the_build_that_made_them(self):
        menus, state = ("menus", "passed"), ("savestate", "passed")
        self.vita.files[f"{games.STATES}/STATE93.BIN"] = b"the owner's own"
        self.assertEqual(self.starts(), {"stock": menus, "fork": menus})
        self.assertEqual(self.starts(), {"stock": state, "fork": state})
        (self.root / "plugin").write_bytes(b"a newer plugin")
        self.assertEqual(self.starts("--profile", "stock"), {"stock": state})
        self.assertEqual(self.starts(), {"stock": state, "fork": menus})
        self.assertEqual(sum(p.startswith(games.STATES) for p in self.vita.files), 3, "the outdated one is gone")
        self.vita.states_work = False
        self.assertEqual(self.starts("--profile", "stock"), {"stock": ("savestate", "wrong-screen")})
        self.vita.states_work = True
        self.assertEqual(self.starts("--profile", "stock"), {"stock": menus})
        self.bench("games-restore", "--savestates")
        self.assertEqual([p for p in self.vita.files if p.startswith(games.STATES)], [f"{games.STATES}/STATE93.BIN"])

    def test_builds_with_the_same_psp_side_share_a_scene(self):
        import bench
        (self.root / "side").write_bytes(b"the PSP side")
        config = json.loads((self.root / "games.json").read_text())
        config["profiles"]["fork"]["psp_side"] = str(self.root / "side")
        (self.root / "newer").write_bytes(b"a newer plugin")
        config["profiles"]["newer"] = {**config["profiles"]["fork"], "plugin": str(self.root / "newer")}
        (self.root / "games.json").write_text(json.dumps(config))
        both = ("--profile", "fork", "--profile", "newer")
        self.assertEqual([start for start, _ in self.starts(*both).values()], ["menus", "savestate"])
        self.vita.faults = {"driven": "crash"}
        self.starts("--profile", "newer")
        self.vita.faults = {}
        self.assertEqual(self.starts("--profile", "fork"), {"fork": ("savestate", "passed")}, "a later crash keeps the scene")
        self.assertTrue(bench.state_key({"psp_sides": {}}, "game", "fork") == "game/fork")

    def test_freeze_continue_and_restore(self):
        before = dict(self.vita.files)
        self.vita.faults = {"playing": "freeze"}
        code, result = self.bench("games", "--runs", "1")
        self.assertEqual((code, result["done"], result["continues"]), (4, 1, True))
        self.vita.boot()
        self.vita.sleep(60)
        self.assertEqual(self.bench("live")[0], 1, "other sessions stay away")
        self.assertEqual(self.bench("games", "--runs", "3")[0], 2, "not the same session")
        code, result = self.bench("games", "--runs", "1")
        self.assertEqual((code, result["summary"]["game"]["stock"]["outcomes"]), (1, {"console-frozen": 1}))
        self.assertEqual(result["summary"]["game"]["fork"]["passed"], 1)
        self.bench("games-restore", "--savestates")
        self.assertEqual(self.vita.files, before)
        self.vita.faults = {"playing": "freeze"}
        self.bench("games", "--runs", "1")
        self.vita.boot()
        self.vita.sleep(60)
        self.assertTrue(self.bench("games-restore")[1]["restored"])
        self.assertEqual(self.vita.files, before)

    def test_missing_pictures_stop_it_before_the_vita_is_touched(self):
        for path in (self.root / "references/game/playing").iterdir():
            path.unlink()
        code, result = self.bench("games")
        self.assertEqual((code, result["missing"]), (4, ["picture of game/playing: run games-learn game"]))
        self.assertEqual(self.vita.commands, [])
        self.assertEqual(self.bench("launch-test", "--runs", "1")[0], 0, "a launch test needs only the first screens")

    def test_a_look_is_a_choice_in_the_config(self):
        path = self.root / "games.json"
        for value, code in ((60, 0), ("60", 2), (-1, 2), (601, 2), (True, 2)):
            path.write_text(json.dumps({"profiles": {"stock": {}}, "games": {"game": {"look_s": value}}}))
            with self.subTest(value):
                self.assertEqual(self.bench("games", "--runs", "1")[0], code)
        self.assertEqual(len(list(self.root.glob("runs/*/01-game-stock/scene-0*.png"))), 4)

    def test_a_refused_vita_leaves_no_session(self):
        self.vita.files[games.PSP_SIDE] = b"mine"
        self.assertEqual(self.bench("games")[0], 1)
        self.assertFalse(bench.GAMES_STATE.exists())


if __name__ == "__main__":
    unittest.main()
