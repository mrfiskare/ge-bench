# SPDX-License-Identifier: GPL-3.0-or-later
"""Unattended trials of real PSP games: launch, play, measure, and recover when something hangs.

bench.py owns the command line and the connection. Everything here gets `call(*vitactl_arguments, timeout=)`,
which returns vitactl's answer or raises an exception with its exit code in `code`, so that the tests can put a
simulated Vita behind it.
"""
import contextlib
import hashlib
import json
from pathlib import Path
import re
import secrets
import statistics
import struct
import time
import zlib

import playbook

APP = "PSPEMUCFW"
GUARD_DIR = "ux0:data/ge-bench-guard"
GUARD = "ur0:tai/gebench-guard.suprx"
SUPRX = "ur0:tai/gebench-nativeres.suprx"
TAI = "ur0:tai/config.txt"
SEPLUGINS = "ux0:pspemu/seplugins"
PLUGIN_LIST = f"{SEPLUGINS}/plugins.txt"
PSP_SIDE = f"{SEPLUGINS}/nativeres.prx"
NATIVERES = "ux0:data/nativeres"
BLOCK_START = b"\n# ge-bench game session; tools/bench.py games-restore removes it\n"
BLOCK_END = b"# end of ge-bench game session\n"
OWN_FILES = [GUARD, SUPRX, *(f"{GUARD_DIR}/{n}" for n in ("request", "arm", "state", "picture", "sample.tsv")),
             f"{NATIVERES}/bench.arm", f"{NATIVERES}/bench.tsv"]
STATES = "ux0:pspemu/PSP/SAVESTATE"
SLOTS = range(90, 100)
# Captured frames that a diagnostic build of the fork writes (its GE_ORACLE option). They hold game memory.
FRAMES = [f"{NATIVERES}/{name}.bin" for name in (*(f"ge-frame-{i:02}" for i in (*range(40), *range(90, 98))), *(f"ge-oracle-{i}" for i in (1, 2, 3)))]
WRITE_ROOTS = [*FRAMES, TAI, *(f"{STATES}/STATE{slot}.BIN" for slot in SLOTS), *OWN_FILES, PLUGIN_LIST, PSP_SIDE, f"{NATIVERES}/log.txt"]

# The guard and the recorder both measure this window, counted from when they accept the request.
WARMUP, SAMPLE, HOLD = 4, 5, 10
ANSWER = 60  # seconds the recorder may take to answer; a heavy game leaves its thread little time
PICTURE = {"small": 12, "full": 60}  # seconds a picture may take; a full one is slow when a build draws one frame a second
PATIENCE_MS, LOOK_EVERY = 300000, 15  # with "look_s": the least time for a checkpoint, and seconds between its pictures
UNSURE, BURST = 90, 5  # with "look_s": seconds before a harmless step goes on unrecognized, and small pictures in a row
PRESS_AGAIN = 6  # seconds an unchanged menu is watched before its button is pressed once more
UNREACHABLE = 4
# After this many freezes a game is not started again with the same setup.
MAX_FREEZES = 2
PASSED = "passed"
READY = "xmb/ready"

# From a fresh XMB to the running game. Every "seek" presses a button until the screen shows what it looks for.
XMB_ROUTE = [
    {"see": READY, "timeout": 90},
    {"press": "left", "times": 8},
    {"seek": "xmb/game-column", "press": "right", "times": 8},
    {"press": "up", "times": 8},
    {"seek": "xmb/memory-stick", "press": "down", "times": 8},
    {"press": "cross", "pause": 4},  # the list has to load
    {"seek": "GAME/xmb-entry", "press": "down", "times": 60},
    {"press": "cross"},
]


class GameError(Exception):
    """A step of a trial failed. The outcome says how."""

    def __init__(self, message, code=1, **details):
        super().__init__(message)
        self.code, self.details = code, details


class Frozen(GameError):
    """The Vita stopped answering."""


class NotMeasured(GameError):
    """The game went fine, but the numbers are missing or not valid."""


@contextlib.contextmanager
def measuring():
    try:
        yield
    except Frozen:
        raise
    except GameError as error:
        raise NotMeasured(str(error), 3) from error


class NeedsPerson(GameError):
    """Only someone at the Vita can go on. The session is saved and can be continued."""


# --- pictures ---------------------------------------------------------------------------------

def parse_picture(data, token):
    """(width, height, RGB) of a complete picture with this token, else None."""
    head = re.match(rb"gg1\t([0-9a-f]{16})\t(\d+)\t(\d+)\t(?:\d+\t)? *\n", data[:64])
    if not head or head[1].decode() != token:
        return None
    width, height = int(head[2]), int(head[3])
    return (width, height, data[64:]) if len(data) == 64 + width * height * 3 else None


def replaced(data):
    """Whether the guard saw another picture on screen after each of its copies, so that this one may be torn."""
    return re.match(rb"gg1\t[0-9a-f]{16}\t\d+\t\d+\t0\t", data[:64]) is not None


def png(picture):
    width, height, rgb = picture
    rows = b"".join(b"\0" + rgb[y * width * 3:(y + 1) * width * 3] for y in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def difference(one, other, region=(0, 0, 1, 1)):
    """Share of the points in a region that clearly differ. The region is in fractions of the picture."""
    if one[:2] != other[:2]:
        return 1.0
    width, height = one[:2]
    x0, y0 = int(region[0] * width), int(region[1] * height)
    x1 = max(x0 + 1, min(width, round((region[0] + region[2]) * width)))
    y1 = max(y0 + 1, min(height, round((region[1] + region[3]) * height)))
    different = 0
    for y in range(y0, y1):
        a, b = (p[2][(y * width + x0) * 3:(y * width + x1) * 3] for p in (one, other))
        if a != b:
            different += sum(abs(a[i] + a[i + 1] + a[i + 2] - b[i] - b[i + 1] - b[i + 2]) > 96
                             for i in range(0, len(a), 3))
    return different / ((x1 - x0) * (y1 - y0))


def letters(picture, region):
    """The near-white points in a region: the text of a selected menu line, whatever moves behind it."""
    width, height, rgb = picture
    return {(x, y) for y in range(int(region[1] * height), int((region[1] + region[3]) * height))
            for x in range(int(region[0] * width), int((region[0] + region[2]) * width))
            for point in (rgb[(y * width + x) * 3:][:3],) if min(point) >= 165 and max(point) - min(point) <= 45}


def same_letters(one, other, regions, share=0.75):
    """Whether two pictures have the same white letters in every region.

    The same menu drawn by the PSP and natively shared 83% and more; other screens of the first two games up to 51%."""
    if one[:2] != other[:2]:
        return False
    pairs = [(letters(one, region), letters(other, region)) for region in regions]
    return all(min(len(a), len(b)) >= 12 and len(a & b) >= share * max(len(a), len(b)) for a, b in pairs)


def shrink(picture, size=(240, 136)):
    """The small picture that the guard would have made of this full one: the same points."""
    width, height, rgb = picture
    if width <= size[0]:
        return picture
    starts = [((y * height // size[1]) * width + x * width // size[0]) * 3 for y in range(size[1]) for x in range(size[0])]
    return (*size, b"".join(rgb[i:i + 3] for i in starts))


def blank(picture):
    """Nothing on the screen but one colour."""
    first = picture[2][:3] * (picture[0] * picture[1])
    return difference(picture, (*picture[:2], first)) < 0.001


class References:
    """What each screen looks like, in private files. A screen can have several pictures, one per renderer."""

    def __init__(self, root):
        self.root = Path(root)

    def of(self, name):
        found = []
        for path in sorted((self.root / name).glob("*.json")):
            meta = json.loads(path.read_text(encoding="utf-8"))
            found.append(((*meta["size"], path.with_suffix(".rgb").read_bytes()), meta["region"], meta["tolerance"]))
        return found

    def matches(self, name, picture, lines=None):
        """`lines` are regions with white letters, which then decide instead of the learned region."""
        if lines:
            return any(same_letters(picture, saved, lines) for saved, _, _ in self.of(name))
        return any(difference(picture, saved, region) <= tolerance for saved, region, tolerance in self.of(name))

    def names(self, group):
        folder = self.root / group
        return [f"{group}/{p.name}" for p in sorted(folder.iterdir()) if p.is_dir()] if folder.is_dir() else []

    def add(self, name, small, full, region=None, tolerance=None, same_as=(), lines=None):
        """Save a screen, unless the pictures could not tell it from another one of the same game.

        `same_as` names screens that really are the same, such as a menu whose first line is already selected."""
        region = region or [0, 0, 1, 1]
        tolerance = 0.04 if tolerance is None else tolerance
        if (len(region) != 4 or not all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in region)
                or not region[2] or not region[3] or not 0 <= tolerance <= 0.5):
            raise GameError("a region is [left, top, width, height] in fractions of the screen", 2)
        if lines and not same_letters(small, small, lines):
            raise GameError(f"{name} has no white letters where its playbook says; is the right line selected?", 2)
        for other in self.names(name.split("/")[0]):
            for saved, _, _ in self.of(other):
                # "The XMB is up" may be any of its screens: it opens where it was left.
                if (other != name and other not in same_as and READY not in (name, other)
                        and (same_letters(small, saved, lines) if lines else difference(small, saved, region) <= tolerance)):
                    raise GameError(f"{name} looks like {other} there; choose a region where they differ, "
                                    "or name it in same_as if it is the same screen", 2)
        folder = self.root / name
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / hashlib.sha256(small[2]).hexdigest()[:12]
        path.with_suffix(".rgb").write_bytes(small[2])
        path.with_suffix(".png").write_bytes(png(full))
        path.with_suffix(".json").write_text(json.dumps(
            {"size": small[:2], "region": region, "tolerance": tolerance}), encoding="utf-8")


# --- the Vita ---------------------------------------------------------------------------------

class Console:
    """The Vita as a trial needs it: every wait ends, and a lost connection becomes Frozen."""

    def __init__(self, call, scratch, *, auto_restart=False, say=lambda text: None,
                 clock=time.monotonic, sleep=time.sleep):
        self.raw, self.scratch = call, Path(scratch)
        self.auto_restart, self.say, self.clock, self.sleep = auto_restart, say, clock, sleep
        self.armed_until = 0
        self.running = False  # a guard inside Adrenaline has reported
        self.replaced = False  # the last picture may be torn, by the copying and not on screen
        self.scratch.mkdir(parents=True, exist_ok=True)

    def call(self, *args, timeout=25):
        """One attempt, for commands that must not run twice."""
        try:
            return self.raw(*args, timeout=timeout)
        except Exception as error:
            if getattr(error, "code", None) in (3, UNREACHABLE) and not self.answers():
                raise Frozen(f"the Vita stopped answering during {args[0]}") from error
            raise GameError(str(error), getattr(error, "code", 1)) from error

    def repeat(self, *args):
        """For commands that can safely run again: Wi-Fi drops now and then."""
        for attempt in range(3):
            try:
                return self.call(*args)
            except Frozen:
                raise
            except GameError as error:
                if attempt == 2 or error.code not in (3, UNREACHABLE):
                    raise
                self.sleep(1)

    def answers(self, seconds=30):
        deadline = self.clock() + seconds
        while True:
            try:
                self.raw("status", timeout=15)
                return True
            except Exception as error:
                if getattr(error, "code", None) not in (1, 3, UNREACHABLE):
                    raise
            if self.clock() >= deadline:
                return False
            self.sleep(2)

    def get(self, remote):
        """The contents of a file, or None if it is not there."""
        local = self.scratch / "download.bin"
        try:
            self.repeat("download", remote, local)
        except Frozen:
            raise
        except GameError as error:
            if "Remote file does not exist" in str(error):
                return None
            if re.search(r"Downloaded \d+ bytes but the Vita reported \d+", str(error)):
                return b""  # being written right now
            raise
        return local.read_bytes()

    def get_log(self, remote):
        """A file that may grow during a download, which get() returns as empty: ask again a few times."""
        for _ in range(5):
            data = self.get(remote)
            if data != b"":
                return data
            self.sleep(1)
        return self.get(remote)

    def put(self, remote, data):
        local = self.scratch / "upload.bin"
        local.write_bytes(data)
        self.repeat("upload", local, remote)

    def delete(self, *paths):
        for path in paths:
            self.repeat("delete", path)

    def wait(self, look, seconds, what, interval=0.5):
        """The first true answer of look()."""
        deadline = self.clock() + seconds
        while True:
            self.keep_alive()
            result = look()
            if result:
                return result
            if self.clock() >= deadline:
                raise GameError(f"{what} did not come within {seconds} s", 3)
            self.sleep(interval)

    def names(self, folder):
        try:
            return {entry["name"].lower() for entry in self.repeat("ls", folder)["entries"]}
        except Frozen:
            raise
        except GameError as error:
            if "Remote directory does not exist" in str(error):
                return set()
            raise

    # The guard.

    def ask(self, word):
        token = secrets.token_hex(8)
        self.put(f"{GUARD_DIR}/request", f"{token} {word}\n".encode())
        return token

    def picture(self, size="small"):
        token = self.ask(size)

        def look():
            data = self.get(f"{GUARD_DIR}/picture") or b""
            self.replaced = replaced(data)
            return parse_picture(data, token)
        return self.wait(look, PICTURE[size], "a picture of the screen", 0.3)

    def savestate(self, word, slot):
        """Have Adrenaline save or load a slot, and wait until the game goes on."""
        token = self.ask(f"{word}{slot}")

        def done():
            text = (self.get(f"{GUARD_DIR}/state") or b"").decode("utf-8", "replace")
            if f"failed\t{token}" in text:
                raise GameError(f"Adrenaline did not {word} the save state ({text.split()[-1]})")
            return text == f"gg1\tdone\t{token}\n"
        self.wait(done, 45, f"the end of the {word}", 0.5)

    def keep_alive(self, seconds=120):
        """Have the guard restart the Vita unless it hears from us again. Only with the owner's consent."""
        if self.auto_restart and self.running and self.clock() > self.armed_until - 60:
            self.put(f"{GUARD_DIR}/arm", f"{secrets.token_hex(8)} {seconds}\n".encode())
            self.armed_until = self.clock() + seconds

    def disarm(self):
        if self.armed_until:
            self.put(f"{GUARD_DIR}/arm", f"{secrets.token_hex(8)} 0\n".encode())
            self.armed_until = 0

    def start(self, launch):
        """Start Adrenaline and wait for the guard inside it."""
        self.delete(*(f"{GUARD_DIR}/{n}" for n in ("state", "request", "arm", "picture", "sample.tsv")))
        self.armed_until = 0
        launch()
        self.wait(lambda: (self.get(f"{GUARD_DIR}/state") or b"").startswith(b"gg1\tstarted"), 60,
                  "a sign of life from Adrenaline")
        self.running = True
        self.keep_alive()

    def close(self):
        """Close Adrenaline and make sure that it is gone. Returns how, for the record."""
        self.running = False
        if not self.answers():
            return self.recover("the Vita does not answer")
        try:
            try:
                self.disarm()
                self.call("release", "all")
            except Frozen:
                raise
            except GameError:
                pass  # The restart below still closes everything.
            try:
                self.call("quit", APP)
            except Frozen:
                raise
            except GameError as error:
                self.say(f"quit: {error}")  # also when it had already closed by itself
            self.sleep(3)
            if not self.names(GUARD_DIR):
                return "closed"  # no guard has run since the plugins changed, so there is nobody to ask
            token = self.ask("small")
            self.sleep(3)
            if parse_picture(self.get(f"{GUARD_DIR}/picture") or b"", token):
                return self.recover("Adrenaline does not close")
        except Frozen as error:
            return self.recover(str(error))
        return "closed"

    def recover(self, why):
        """Get back to a working LiveArea, by the gentlest means that work."""
        self.say(f"Recovering: {why}")
        if self.answers():
            if 0 < self.armed_until <= self.clock():
                self.armed_until = 0  # its time ran out while we were waiting, and now it is back
                self.sleep(15)
                return "restarted by the guard"
            if self.auto_restart:
                try:
                    self.raw("reboot", "--yes", "--wait", timeout=240)
                    self.armed_until = 0
                    self.sleep(15)  # LiveArea is not ready as soon as the network is
                    return "restarted from the PC"
                except Exception as error:
                    self.say(f"restart: {error}")
        elif self.armed_until:
            # The guard's timer still runs, unless the whole system hangs.
            self.sleep(max(0, self.armed_until - self.clock()))
            if self.answers(150):
                self.armed_until = 0
                self.sleep(15)
                return "restarted by the guard"
        raise NeedsPerson(f"{why}. Hold the power button until the Vita is off, switch it on, "
                          "wait for LiveArea and run the same command again; it continues from here.", UNREACHABLE)


    def run(self, action):
        """Something that can safely be done again after the Vita had to be restarted."""
        try:
            return action()
        except Exception as error:
            if not isinstance(error, Frozen) and getattr(error, "code", None) not in (3, UNREACHABLE):
                raise
            if not self.answers():
                self.recover("the Vita stopped answering while its plugins were changed")
            return action()


# --- what is installed for a session ----------------------------------------------------------

def without_block(text):
    start = text.find(BLOCK_START)
    end = text.find(BLOCK_END, start)
    return text if start < 0 or end < 0 else text[:start] + text[end + len(BLOCK_END):]


def without_psp_side(text):
    return b"".join(line for line in text.splitlines(keepends=True)
                    if b"/nativeres.prx" not in line.lower() and not line.startswith(b"# NativeRes capture plugin"))


def recorded_frames(console):
    present = console.names(NATIVERES)
    return [path for path in FRAMES if path.rsplit("/", 1)[1] in present]


def fetch_frames(console, directory):
    """Move recorded frames to the PC: each is deleted only once it is saved here."""
    paths = recorded_frames(console)
    for path in paths:
        data = console.get(path)
        if not data:
            raise GameError(f"could not download {path}")
        directory.mkdir(exist_ok=True)
        (directory / path.rsplit("/", 1)[1]).write_bytes(data)
        console.delete(path)
    return len(paths)


class Setup:
    """Installs one profile at a time. Removing touches only our own lines, whatever else has changed since."""

    def __init__(self, console, guard, reload, save):
        self.console, self.guard, self.reload, self.save = console, Path(guard), reload, save

    def begin(self, backup):
        """Refuse a Vita on which stock would not be stock, and keep copies of what will be edited."""
        get = self.console.get
        tai, plugins = get(TAI), get(PLUGIN_LIST)
        if tai is None:
            raise GameError(f"cannot read {TAI}")
        if get("ux0:tai/config.txt") is not None or get(f"{SEPLUGINS}/EPIplugins.txt") is not None:
            raise GameError("only ur0:tai/config.txt and plugins.txt are supported")
        if (re.search(rb"native-?res", without_block(tai) + (plugins or b""), re.I) or get(PSP_SIDE) is not None
                or any(get(path) is not None for path in (GUARD, SUPRX))):
            raise GameError("NativeRes or files of ge-bench are already installed; remove them first, "
                            "or run games-restore after an interrupted session")
        if self.frames():
            raise GameError(f"there are recorded frames in {NATIVERES} already; move them away first")
        backup = Path(backup)
        backup.mkdir(parents=True, exist_ok=True)
        (backup / "tai-config.txt").write_bytes(tai)
        if plugins is not None:
            (backup / "plugins.txt").write_bytes(plugins)
        self.save({"had_plugin_list": plugins is not None, "backup": str(backup), "slots": [], "frames": True})
        self.console.put(GUARD, self.guard.read_bytes())

    def frames(self):
        return recorded_frames(self.console)

    def use(self, plugin):
        """Stock Adrenaline with the guard, or with a NativeRes plugin as well."""
        return self.console.run(lambda: self.install(plugin))

    def install(self, plugin):
        self.remove_plugin()
        self.edit_tai(b"")
        lines = f"*{APP}\n{GUARD}\n"
        if plugin:
            self.console.put(SUPRX, Path(plugin).read_bytes())
            lines += f"{SUPRX}\n"
        self.edit_tai(BLOCK_START + lines.encode() + BLOCK_END)
        return self.reload()

    def edit_tai(self, block):
        current = self.console.get(TAI)
        if not current:
            raise GameError(f"cannot read {TAI}")
        changed = without_block(current) + block
        if changed != current:
            self.console.put(TAI, changed)

    def remove_plugin(self):
        """NativeRes puts its PSP half and a line for it in place by itself."""
        plugins = self.console.get(PLUGIN_LIST)
        if plugins and without_psp_side(plugins) != plugins:
            self.console.put(PLUGIN_LIST, without_psp_side(plugins))
        self.console.delete(PSP_SIDE, f"{NATIVERES}/log.txt")

    def free_slot(self, deployment):
        """A slot nobody uses, noted as ours before anything is written to it."""
        used = self.console.names(STATES)
        for slot in SLOTS:
            if f"state{slot}.bin" not in used and slot not in deployment["slots"]:
                deployment["slots"].append(slot)
                self.save(deployment)
                return slot
        return None

    def end(self, deployment):
        self.console.run(lambda: self.uninstall(deployment))

    def uninstall(self, deployment):
        self.edit_tai(b"")  # first, so that it never names a file that is gone
        self.remove_plugin()
        if not deployment["had_plugin_list"] and not (self.console.get(PLUGIN_LIST) or b"").strip():
            self.console.delete(PLUGIN_LIST)
        self.console.delete(*OWN_FILES, *(f"{STATES}/STATE{slot}.BIN" for slot in deployment["slots"]))
        if deployment.get("frames"):  # there were none before the session
            self.console.delete(*self.frames())
        self.reload()


# --- looking at the screen --------------------------------------------------------------------

class Watcher:
    """Recognizes screens by their pictures. Two looks in a row must agree, so a transition does not count."""

    def __init__(self, console, references, game, directory):
        self.console, self.references, self.game, self.directory = console, references, game, Path(directory)
        self.before = None
        self.lines = {}  # screen: where the playbook says that its white letters decide
        self.waiting = {}  # checkpoint: since when, or None once its button was pressed again
        self.unsure = None  # seconds after which a checkpoint with "anyway" is passed without being recognized
        self.unrecognized, self.since = [], {}

    def name(self, name):
        return name.replace("GAME/", f"{self.game}/")

    def looks(self, name):
        return all(self.references.matches(name, self.console.picture(), self.lines.get(name)) for _ in range(2))

    def see(self, name, seconds):
        self.need(name)
        self.console.wait(lambda: self.looks(name), seconds, f"the screen {name}")

    def need(self, name):
        if not self.references.of(name):
            raise GameError(f"nobody has shown me {name} yet; run games-learn", 2)

    def seek(self, name, press, times):
        self.need(name)
        for _ in range(times + 1):
            self.console.sleep(0.6)  # let the menu settle
            if self.looks(name):
                return
            press()
        raise GameError(f"{name} did not come up in {times} presses", 3)

    def moved(self):
        """The picture after the button was held is not the one from before."""
        return self.before is not None and difference(self.before, self.console.picture()) > 0.02

    def observe(self, step):
        """For playbook.execute: a reply, or None to be asked again."""
        if step.get("judge") == "moved":
            if self.moved():
                return {"result": "pass", "evidence": "the picture changed while the button was held"}
            return {"result": "fail", "evidence": "the picture is the same as before the button was held"}
        name = f"{self.game}/{step['checkpoint']}"
        self.need(name)
        pressed = "again" in step and self.waiting.setdefault(name, self.console.clock()) is None
        if self.looks(name):
            return {"result": "pass", "evidence": f"looks like {name}" + (", after a second press" if pressed else "")}
        # A press can get lost. Only where the playbook allows it, and only while the old screen is still there.
        if "again" in step and not pressed and self.console.clock() - self.waiting[name] >= PRESS_AGAIN \
                and self.looks(f"{self.game}/{step['again']['from']}"):
            self.waiting[name] = None
            self.console.call("timed-input", 100, step["again"]["target"])
        elif self.unsure and step.get("anyway") and \
                self.console.clock() - self.since.setdefault(name, self.console.clock()) >= self.unsure:
            self.unrecognized.append(step["checkpoint"])
            return {"result": "pass", "evidence": f"NOT recognized as {name}; went on because the next input is harmless"}
        return None


class Teacher(Watcher):
    """Shows each new screen to a person or an agent once, and remembers the answer as a reference."""

    def __init__(self, *args, say):
        super().__init__(*args)
        self.say, self.count = say, 0

    def need(self, name):
        pass

    def show(self, name, expect, seconds=600):
        """The answer to a fresh picture: pass (this is it), next (press once more), wait, or fail."""
        self.count += 1
        stem = self.directory / f"{self.count:03}-{name.replace('/', '-')}"
        full = self.console.picture("full")
        small = shrink(full)  # not a second picture: an animated screen would have changed
        stem.with_suffix(".png").write_bytes(png(full))
        self.say(f"{name}: {expect}\n  look at {stem.with_suffix('.png')}\n  answer in {stem.with_suffix('.json')}, "
                 'for example {"result": "pass", "evidence": "...", "region": [0.1, 0.4, 0.3, 0.1]}')

        def answer():
            try:
                reply = json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))
            except (FileNotFoundError, ValueError):
                return None
            valid = isinstance(reply, dict) and reply.get("result") in ("pass", "next", "wait", "fail")
            return reply if valid else None
        reply = self.console.wait(answer, seconds, f"an answer about {name}", 1)
        if reply["result"] == "pass":
            try:
                self.references.add(name, small, full, reply.get("region"), reply.get("tolerance"),
                                    reply.get("same_as") or (), self.lines.get(name))
            except GameError as error:
                self.say(str(error))
                return {"result": "wait"}
        if reply["result"] == "fail":
            raise GameError(f"{name}: {reply.get('evidence', 'rejected')}")
        return reply

    def known(self, name, seconds):
        """Whether an earlier answer already covers this."""
        if not self.references.of(name):
            return False
        try:
            self.console.wait(lambda: self.looks(name), seconds, name)
            return True
        except Frozen:
            raise
        except GameError:
            return False

    def see(self, name, seconds):
        while not self.known(name, 20) and self.show(name, "wait until it is there")["result"] != "pass":
            pass

    def seek(self, name, press, times):
        for _ in range(times + 1):
            self.console.sleep(0.6)
            if self.references.of(name) and self.looks(name):
                return
            reply = self.show(name, "pass if this is selected, next to press once more")
            while reply["result"] == "wait":
                reply = self.show(name, "pass if this is selected, next to press once more")
            if reply["result"] == "pass":
                return
            press()
        raise GameError(f"{name} did not come up in {times} presses", 3)

    def observe(self, step):
        if step.get("judge") == "moved":
            return super().observe(step)
        name = f"{self.game}/{step['checkpoint']}"
        if self.known(name, 20):
            return {"result": "pass", "evidence": f"looks like {name}"}
        reply = self.show(name, step["expect"])
        return {"result": "pass", "evidence": reply.get("evidence") or "shown"} if reply["result"] == "pass" else None


# --- measuring --------------------------------------------------------------------------------

def percentile(values, share):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def intervals(times_us):
    gaps = [(b - a) / 1000 for a, b in zip(times_us, times_us[1:])]
    return {f"p{p}": round(percentile(gaps, p / 100), 2) for p in (50, 95, 99)} if gaps else {}


def read_sample(text, token):
    """How often the displayed picture changed. Made the same way with and without a renderer plugin."""
    lines = text.splitlines()
    if len(lines) < 3 or lines[0] != f"gg1\tstart\t{token}" or not re.fullmatch(r"(end|error)\t\d+", lines[-1]):
        return None
    rows = [(int(us), int(changed, 16), base) for us, changed, base in (line.split("\t")[1:] for line in lines[1:-1])]
    if lines[-1] != f"end\t{len(rows)}":
        raise GameError("the guard could not read the displayed picture")
    seconds = (rows[-1][0] - rows[0][0]) / 1e6
    # A vblank that was missed could hide a change, so the count would not be comparable.
    if seconds < SAMPLE - 0.2 or len(rows) < 0.97 * seconds * 59.94:
        raise GameError("the picture count missed vblanks")
    # A picture that is replaced while it is read changes some rows now and the others at the next vblank. Each row
    # still changes once per picture, so the busiest row counts pictures and the whole grid would count some twice.
    changes = max(([us for us, changed, _ in rows if changed >> row & 1] for row in range(17)), key=len)
    return {"changes_per_s": round(len(changes) / seconds, 2), "interval_ms": intervals(changes), "vblanks": len(rows),
            "vblanks_with_any_change": sum(changed != 0 for _, changed, _ in rows),
            "vblanks_with_partial_change": sum(changed not in (0, 0x1ffff) for _, changed, _ in rows),
            "buffers": len({base for _, _, base in rows})}


def ages(times):
    """How old a native picture is when it first shows: from the game's flip on the PSP to the Vita's display call.

    The PSP and the Vita have their own clocks. The flip that the plugin noticed fastest aligns them, so every age is too
    short by that one delay. Recorders before "seen" give no ages."""
    both = times["game"].keys() & times["seen"].keys()
    if not both:
        return {}
    offset = min(times["seen"][frame] - times["game"][frame] for frame in both)
    found = [(shown - times["game"][frame] - offset) / 1000 for frame, shown in times.get("native", {}).items() if frame in both]
    return {"frames": len(found), **{f"p{p}": round(percentile(found, p / 100), 1) for p in (50, 95, 99)}} if found else {}


def read_recording(text, seconds=SAMPLE):
    """The recorder's own count of game frames, and of what NativeRes showed for them."""
    if not re.search(r"^gb1\tend\t0\t0$", text, re.M):
        raise GameError("the recorder lost events, so its recording is invalid")
    events, times = {}, {"game": {}, "seen": {}}
    for kind, value, frame in re.findall(r"^gb1\t(\w+)\t(\d+)\t(\d+)$", text, re.M):
        events.setdefault(kind, []).append(int(value))
        times.setdefault(kind, {})[int(frame)] = int(value)
    shown = {kind: len(events.get(kind, [])) for kind in ("native", "repeat", "fallback")}
    return {"game_fps": round(len(events.get("game", [])) / seconds, 2),
            "native_fps": round(shown["native"] / seconds, 2), **shown, "age_ms": ages(times),
            "native_interval_ms": intervals(events.get("native", [])),
            "clocks_mhz": {k: [int(a), int(b)] for k, a, b in re.findall(r"^env\t(\w+)_mhz\t(\d+)\t(\d+)$", text, re.M)}}


def read_reasons(text):
    """Totals since the start of the game that the fork writes to its log: frames taken, rejected and why."""
    found = re.findall(r"ge-gxm capture frames=(\d+) accepted=(\d+) rejected=(\d+)(?:: (.*))?", text)
    if not found:
        return None
    frames, accepted, rejected, reasons = found[-1]
    result = {"frames": int(frames), "accepted": int(accepted), "rejected": int(rejected), "reasons": {
        name.strip(): int(count) for name, count in re.findall(r"([^,]+?) (\d+)(?:,|$)", reasons.strip())}}
    drawn = re.findall(r"ge-gxm renderer (?:asked=(\d+) )?drawn=(\d+) failed=(\d+)", text)
    if drawn:
        asked, shown, failed = drawn[-1]
        result.update(drawn=int(shown), draw_failures=int(failed))
        if asked:  # how often Adrenaline's display loop wanted a picture; 0: it draws nothing itself
            result["asked"] = int(asked)
    return result


class Measurement:
    """Starts the picture count, and the recorder if there is one, just before the long button press."""

    def __init__(self, console, recorder, seconds=SAMPLE):
        self.console, self.recorder, self.seconds = console, recorder, seconds
        self.token = secrets.token_hex(8)
        self.earliest = self.released = None
        self.texts = {}  # the raw files

    def before_action(self):
        console = self.console
        if self.recorder:
            console.put(f"{NATIVERES}/bench.arm",
                        f"{self.token} {WARMUP * 1000:05} {self.seconds * 1000:05}\n".encode())
            self.earliest = self.ready(f"{NATIVERES}/bench.tsv", f"armed\t{self.token}\n")
        else:
            self.earliest = console.clock()
        self.guard_token = console.ask("sample")
        self.ready(f"{GUARD_DIR}/sample.tsv", f"gg1\tready\t{self.guard_token}\n")

    def ready(self, path, text):
        """Wait for an acknowledgement. Returns when it was last still missing: nothing started before that."""
        missing = self.console.clock()

        def look():
            nonlocal missing
            now = self.console.clock()
            if (self.console.get(path) or b"") == text.encode():
                return True
            missing = now
            return False
        self.console.wait(look, ANSWER, f"readiness in {path}", 0.2)
        return missing

    def after_action(self):
        self.released = self.console.clock()

    def collect(self):
        # The button was down for all of HOLD before the call returned, so it went down no later than this.
        if self.released is None:
            raise GameError("the measured button press never happened")
        if self.released - HOLD > self.earliest + WARMUP:
            raise GameError("the button was pressed too late for the measured window; the connection was slow")
        return self.results()

    def results(self):
        def sample():
            text = (self.console.get(f"{GUARD_DIR}/sample.tsv") or b"").decode("utf-8", "replace")
            if text.startswith("gg1\tstart"):
                self.texts["sample"] = text
            return read_sample(text, self.guard_token)
        result = {"picture": self.console.wait(sample, 15, "the picture count")}
        if self.recorder:
            def recording():
                text = (self.console.get(f"{NATIVERES}/bench.tsv") or b"").decode("utf-8", "replace")
                return text if re.search(r"^gb1\t(end|error)\t0\t0$", text, re.M) else None
            self.texts["bench"] = self.console.wait(recording, WARMUP + self.seconds + 11, "the recording")
            result["recorder"] = read_recording(self.texts["bench"], self.seconds)
        return result


# --- one trial --------------------------------------------------------------------------------

def measured_step(book):
    holds = [s for s in book["steps"] if s.get("target") and s["ms"] == HOLD * 1000]
    if len(holds) != 1:
        raise GameError(f"the playbook needs exactly one button press of {HOLD} s to measure", 2)
    return holds[0]


def until_first_checkpoint(book):
    return {**book, "steps": book["steps"][:1]}


def without_start_times(book, patient=False, least=0):
    """The times in a playbook count from the launch. Here the picture decides, with that much more patience."""
    steps = []
    for step in book["steps"]:
        step = dict(step)
        if "checkpoint" in step:
            start = step.pop("not_before_ms", 0)
            step["timeout_ms"] = 600000 if patient else \
                min(600000, max(least, step.get("timeout_ms", 30000) + start + 30000))
        steps.append(step)
    return {**book, "steps": steps}


class Shortcut:
    """A save state of one game in one setup, made just before the measured scene.

    It holds the PSP side of the renderer plugin too, so only builds with the same PSP side can share it."""

    def __init__(self, new_slot, note, saved=None):
        self.new_slot, self.note, self.saved = new_slot, note, saved
        self.usable = saved != "failed"

    def give_up(self):
        self.usable = False
        self.note("failed")


def split_states(kept, valid, present):
    """What to do with save states from earlier sessions: (use, delete). `valid` is what each must have been made with.

    States of games and setups that are not part of this session stay as they are."""
    use, delete = {}, []
    for key, state in kept.items():
        if key not in valid or f"state{state['slot']}.bin" not in present:
            continue
        if state["made_with"] == valid[key]:
            use[key] = state["slot"]
        else:
            delete.append(state["slot"])
    return use, delete


def scene_start(book):
    """The checkpoint right before the measured button press."""
    steps = book["steps"]
    return max(i for i, s in enumerate(steps[:steps.index(measured_step(book))]) if "checkpoint" in s)


def from_scene(book):
    """The part that is played after a save state. A press that is repeated on a skipped screen is not needed there."""
    steps = [dict(step) for step in book["steps"][scene_start(book):]]
    shown = {step.get("checkpoint") for step in steps}
    for step in steps:
        if "again" in step and step["again"]["from"] not in shown:
            del step["again"]
    return {**book, "steps": steps}


def follow(console, watcher, route, log):
    """Walk through the XMB."""
    def press(button):
        console.call("timed-input", 100, button)
    for step in route:
        log(step.get("see") or step.get("seek") or f"press {step['press']}")
        if "see" in step:
            watcher.see(watcher.name(step["see"]), step.get("timeout", 30))
        elif "seek" in step:
            watcher.seek(watcher.name(step["seek"]), lambda: press(step["press"]), step["times"])
        else:
            for _ in range(step.get("times", 1)):
                press(step["press"])
            console.sleep(step.get("pause", 0))


def trial(console, watcher, book, game, profile, directory, *, launch_only=False, shortcut=None):
    """Launch, play, measure and close. Always returns what happened; only NeedsPerson gets out."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    result = {"outcome": None, "reached": "nothing", "launch": game.get("launch", "xmb")}
    timeline = (directory / "timeline.jsonl").open("w", encoding="utf-8")
    begun = console.clock()

    def log(step, **details):
        result["reached"] = step
        timeline.write(json.dumps({"at_s": round(console.clock() - begun, 2), "step": step, **details}) + "\n")
        timeline.flush()

    recorder = bool(profile.get("plugin") and profile.get("recorder"))
    measurement = None if launch_only else Measurement(console, recorder)
    watcher.lines = {f"{watcher.game}/{s['checkpoint']}": s["letters"] for s in book["steps"] if "letters" in s}
    look = 0 if launch_only else game.get("look_s", 0)
    still = 0 if launch_only else game.get("still_s", 0)
    in_scene, standing = False, None
    watcher.unsure = UNSURE if look else None
    book = without_start_times(until_first_checkpoint(book) if launch_only else book,
                               isinstance(watcher, Teacher), PATIENCE_MS if look else 0)
    hold = None if launch_only else measured_step(book)
    shortcut = shortcut if shortcut and shortcut.usable and not launch_only else None
    loading = shortcut and shortcut.saved is not None
    result["start"] = "savestate" if loading else "menus"
    scene = None if launch_only else book["steps"][scene_start(book)]
    if loading:
        book = from_scene(book)
    expects = {s["checkpoint"]: s for s in book["steps"] if "checkpoint" in s}
    try:
        console.delete(f"{NATIVERES}/log.txt", f"{NATIVERES}/bench.tsv", f"{NATIVERES}/bench.arm")
        log("launch")
        if loading:
            console.start(lambda: console.call("launch", APP))
            log("adrenaline")
            watcher.see(READY, 90)
            log("savestate-load")
            console.savestate("load", shortcut.saved)
        elif result["launch"] == "helper":
            console.start(lambda: console.call("psp-launch", "--path", game["path"], "--idle", timeout=60))
        else:
            console.start(lambda: console.call("launch", APP))
            log("adrenaline")
            follow(console, watcher, game.get("route", XMB_ROUTE), log)
        log("game")

        def save_scene():
            """Only a convenience for the next runs, so a failure costs nothing but that."""
            slot = shortcut.new_slot()
            if slot is None:
                return shortcut.give_up()
            try:
                console.savestate("save", slot)
            except Frozen:
                shortcut.give_up()
                raise
            except GameError as error:
                result["savestate_error"] = str(error)
                return shortcut.give_up()
            shortcut.note(slot)

        def observe(name):
            reply = watcher.observe(expects[name])
            if reply and reply["result"] == "pass" and name == scene["checkpoint"]:
                nonlocal in_scene
                in_scene = True
                if shortcut and not loading:
                    log("savestate-save")
                    save_scene()
            return reply

        unmeasured = []

        def measure(action):
            """With "look_s" the game is watched to the end before an invalid measurement is reported."""
            if unmeasured:
                return None
            try:
                with measuring():
                    return action()
            except NotMeasured as error:
                if not look:
                    raise
                unmeasured.append(error)
                return None

        sizes = ["full", "small"]

        def keep(name):
            """A picture for people. One that does not come is noted; only a lost Vita ends the trial."""
            for size in list(sizes):
                try:
                    shown = console.picture(size)
                except Frozen:
                    raise
                except GameError as error:
                    record({"event": "no-picture", "name": name, "size": size, "error": str(error)})
                    if size == "full":  # it would fail again and cost a minute each time
                        sizes.remove(size)
                else:
                    (directory / f"{name}.png").write_bytes(png(shown))
                    if console.replaced:
                        record({"event": "picture-replaced-while-copied", "name": name, "size": size})
                    return

        def look_on():
            """Stay in the scene without any input. The small pictures in a row show flicker."""
            until, count = console.clock() + look, 0
            while console.clock() < until:
                count += 1
                begin = console.clock()
                keep(f"scene-{count:02}")
                for i in range(BURST):
                    try:
                        (directory / f"burst-{count:02}-{i + 1}.png").write_bytes(png(console.picture()))
                    except Frozen:
                        raise
                    except GameError:
                        break
                console.sleep(max(0, min(begin + LOOK_EVERY, until) - console.clock()))

        def before(step):
            if hold and step == hold:
                watcher.before = console.picture()
                measure(measurement.before_action)

        def record(event):
            if event["event"] == "action-end" and measurement and event.get("ms") == HOLD * 1000:
                measurement.after_action()
            details = {k: v for k, v in event.items() if k not in ("event", "monotonic_ns", "elapsed_ns")}
            timeline.write(json.dumps({"at_s": round(console.clock() - begun, 2), "event": event["event"], **details}) + "\n")
            if event["event"] == "checkpoint-pass":
                log(event["name"])
                if look:  # here, so that a slow picture does not use up the checkpoint's time
                    keep(f"at-{event['name']}")

        try:
            playbook.execute(book, APP, console.call, (lambda name: watcher.observe(expects[name])) if launch_only else observe, record,
                             clock=lambda: int(console.clock() * 1e9), sleep=console.sleep,
                             attach=True, before_action=before)
        except playbook.PlaybookError:
            if look:  # an unknown screen gets no input, but its pictures and the plugin's log are still worth having
                record({"event": "look-at-unknown-screen"})
                look_on()
            raise
        if measurement:
            measured = measure(measurement.collect)
            if measured:
                result["measured"] = measured
            if still:
                log("still")
                standing = Measurement(console, recorder, still)
                standing.before_action()
                found = measure(standing.results)
                if found:
                    result["still"] = found
            if look:
                log("look")
                look_on()
            if unmeasured:
                raise unmeasured[0]
        if look:
            keep("screen")
        else:
            (directory / "screen.png").write_bytes(png(console.picture("full")))
        result["outcome"] = "unrecognized" if watcher.unrecognized else PASSED
        if result.get("measured", {}).get("recorder", {}).get("native") == 0:
            result.update(outcome="not-native", error="the plugin showed none of its own pictures in the measured scene")
    except Frozen as error:
        result.update(outcome="console-frozen", error=str(error))
    except (GameError, playbook.PlaybookError) as error:
        result["error"] = str(error)
        result["outcome"] = diagnose(console, directory, result["reached"], error)
    finally:
        try:
            if result["outcome"] != "console-frozen":
                native = console.get_log(f"{NATIVERES}/log.txt")
                if native is not None:
                    (directory / "nativeres-log.txt").write_bytes(native)
                    reasons = read_reasons(native.decode("utf-8", "replace"))
                    if reasons:
                        result["capture"] = reasons
                if profile.get("plugin") and result["outcome"] == PASSED and not native:
                    # Otherwise a plugin that never loaded would be reported as a fast NativeRes.
                    result.update(outcome="plugin-missing", error="NativeRes left no log, so it probably did not load")
        except GameError as error:
            result.setdefault("error", str(error))
        timeline.close()
        for prefix, taken in (("", measurement), ("still-", standing)):
            for name, text in (taken.texts if taken else {}).items():  # also from a run that failed
                (directory / f"{prefix}{name}.tsv").write_text(text, encoding="utf-8", newline="\n")
    if watcher.unrecognized:
        result["unrecognized"] = watcher.unrecognized
    if loading and not in_scene:  # what goes wrong after that is not the save state's fault
        shortcut.give_up()  # the next run takes the menus again
    try:
        result["closed"] = console.close()
        if result["closed"] != "closed" and result["outcome"] == PASSED:
            result["outcome"] = "did-not-close"
        if profile.get("frames") and result["closed"] == "closed":
            try:
                result["frames"] = console.run(lambda: fetch_frames(console, directory / "frames"))
            except NeedsPerson:
                raise
            except GameError as error:
                result["frames_error"] = str(error)
    except NeedsPerson as error:
        result["closed"] = "needs a person"
        error.details["trial"] = result
        raise
    finally:
        result["seconds"] = round(console.clock() - begun, 1)
        (directory / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def diagnose(console, directory, reached, error):
    """Tell apart what went wrong, from what still responds."""
    if getattr(error, "code", 1) == 2:
        return "not-set-up"
    try:
        shown = console.picture("full")
    except Frozen:
        return "console-frozen"
    except GameError:
        return "launch-error" if reached == "launch" else "adrenaline-stopped"
    (directory / "failure.png").write_bytes(png(shown))
    return "blank-screen" if blank(shown) else "not-measured" if isinstance(error, NotMeasured) else "wrong-screen"


# --- a session of many trials -----------------------------------------------------------------

def order(games, profiles, runs):
    """Every setup once, then backwards, so that a slow drift affects all alike."""
    plan = []
    for run in range(runs):
        for profile in profiles if run % 2 == 0 else profiles[::-1]:
            plan += [{"game": game, "profile": profile, "run": run + 1} for game in games]
    return plan


def session(state, save, run_one, use_profile):
    """Work through the plan. `state` is saved after every step, so the same call continues after a freeze."""
    installed = None
    while len(state["results"]) < len(state["plan"]):
        item = state["plan"][len(state["results"])]
        frozen = sum(r["outcome"] == "console-frozen" or r.get("closed") not in (None, "closed")
                     for r in state["results"] if (r["game"], r["profile"]) == (item["game"], item["profile"]))
        if frozen >= MAX_FREEZES:
            state["results"].append({**item, "outcome": "skipped", "error": "it froze the Vita too often"})
            save()
            continue
        if installed != item["profile"]:
            use_profile(item["profile"])
            installed = item["profile"]
        try:
            result = run_one(item)
        except NeedsPerson as error:
            state["results"].append({**item, **error.details.get("trial", {"outcome": "console-frozen"})})
            save()
            raise
        state["results"].append({**item, **result})
        save()
    return state["results"]


def summarize(results, baseline="stock"):
    """Per game and setup: how reliable it is, how fast, and how much of it was native."""
    groups = {}
    for result in results:
        groups.setdefault(result["game"], {}).setdefault(result["profile"], []).append(result)
    summary = {}
    for game, profiles in groups.items():
        for profile, runs in profiles.items():
            good = [r["measured"] for r in runs if r["outcome"] == PASSED and "measured" in r]
            outcomes = {o: sum(r["outcome"] == o for r in runs) for o in sorted({r["outcome"] for r in runs})}
            entry = {"from_savestate": sum(r.get("start") == "savestate" for r in runs), "runs": len(runs), "passed": outcomes.get(PASSED, 0), "outcomes": outcomes}
            if good:
                rates = [m["picture"]["changes_per_s"] for m in good]
                entry.update(changes_per_s=round(statistics.median(rates), 2), range=[min(rates), max(rates)],
                             interval_p95_ms=statistics.median(m["picture"]["interval_ms"].get("p95", 0) for m in good))
                recorded = [m["recorder"] for m in good if "recorder" in m]
                for key in ("game_fps", "native_fps", "native", "repeat", "fallback") if recorded else ():
                    entry[key] = round(statistics.median(m[key] for m in recorded), 2)
                old = [m["age_ms"]["p50"] for m in recorded if m.get("age_ms")]
                if old:
                    entry["age_p50_ms"] = round(statistics.median(old), 1)
            reasons = {}
            for run in runs:
                for reason, count in run.get("capture", {}).get("reasons", {}).items():
                    reasons[reason] = reasons.get(reason, 0) + count
            if reasons:
                entry["rejected_because"] = dict(sorted(reasons.items(), key=lambda item: -item[1]))
            logged = [run["capture"] for run in runs if "drawn" in run.get("capture", {})]
            if logged and not any(c["drawn"] for c in logged):
                entry["never_drew"] = ("Adrenaline's display loop never asked it for a picture"
                                       if all(c.get("asked") == 0 for c in logged) else "its log counts no drawn frame")
            summary.setdefault(game, {})[profile] = entry
        base = summary[game].get(baseline, {}).get("changes_per_s")
        for profile, entry in summary[game].items():
            if base and profile != baseline and "changes_per_s" in entry:
                entry["percent_vs_stock"] = round(100 * (entry["changes_per_s"] / base - 1), 1)
    return summary


def markdown(summary):
    lines = ["# Real games", ""]
    for game, profiles in summary.items():
        lines += [f"## {game}", "",
                  "| Setup | Passed | Picture changes/s (lowest to highest) | Against stock | Slowest 5% of intervals, ms "
                  "| Native / repeated / fallback frames | Problems |", "|---|---:|---:|---:|---:|---:|---|"]
        for profile, e in profiles.items():
            rate = f"{e['changes_per_s']:.2f} ({e['range'][0]:.2f} to {e['range'][1]:.2f})" if "range" in e else "not measured"
            against = f"{e['percent_vs_stock']:+.1f}%" if "percent_vs_stock" in e else ""
            slow = f"{e['interval_p95_ms']:.1f}" if "range" in e else ""
            native = f"{e['native']:g} / {e['repeat']:g} / {e['fallback']:g}" if "native" in e else "not recorded"
            problems = ", ".join(f"{n} {o}" for o, n in e["outcomes"].items() if o != PASSED) or "none"
            lines.append(f"| {profile} | {e['passed']} of {e['runs']} | {rate} | {against} | {slow} | {native} | {problems} |")
        states = sum(e["from_savestate"] for e in profiles.values())
        if states:
            lines += ["", f"{states} of {sum(e['runs'] for e in profiles.values())} runs started from a save state that "
                      "an earlier run of the same setup made; the others went through the menus."]
        for profile, e in profiles.items():
            if "age_p50_ms" in e:
                lines += ["", f"{profile}: a native picture is typically {e['age_p50_ms']:g} ms old when it first shows."]
            if "never_drew" in e:
                lines += ["", f"**{profile} never drew a native frame:** {e['never_drew']}."]
            if "rejected_because" in e:
                lines += ["", f"Frames that {profile} did not take, all runs, from launch: "
                          + ", ".join(f"{reason} {count}" for reason, count in e["rejected_because"].items()) + "."]
        lines.append("")
    lines += [f"Measured during {SAMPLE} s of a {HOLD} s button press. Picture changes are counted on 17 rows of 32 points of the "
              "displayed picture at every vblank, the same way in every setup. They can miss a change that touches none of "
              "these points, and they are not the game's own frame count.", ""]
    return "\n".join(lines)
