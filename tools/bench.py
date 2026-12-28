#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Device and emulator measurements for scripts and AI agents. Python standard library only.

  bench.py doctor                          what is available, and which commands can run
  bench.py build                           build the device helpers and the NativeRes recorder
  bench.py env                             firmware and clocks of the Vita
  bench.py gxm [--on vita|vita3k|both]     measure the ge-gxm conformance suite
  bench.py live [--scene NAME ...]         record NativeRes presenting generated PSP scenes
  bench.py overhead                        stock Adrenaline, NativeRes and the recorder compared
  bench.py games [--game G] [--runs N]     real games, stock against NativeRes, without anyone watching
  bench.py launch-test                     only how reliably they start
  bench.py games-check | games-learn GAME | games-restore   prepare for it, and clean up after it
  bench.py compare BEFORE AFTER            fail if AFTER regressed; takes names from "runs"
  bench.py runs | keep RUN | clean         list results, protect one from cleanup, clean up now
  bench.py restore                         undo an interrupted live session (done automatically, too)

Standard output is one JSON object; progress goes to standard error. Exit codes: 0 success, 1 failure or
regression, 2 usage, 3 timeout, 4 not run (a target is not available), 5 another measurement is running.
Results go to local/runs/<time>-<name>/, with result.json in each.

The Vita is reached through ge-vita-companion (GE_VITA_COMPANION, default ../ge-vita-companion),
the emulator is the official build pinned in ge-gxm (GE_GXM, default ../ge-gxm).
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import statistics
import struct
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "local"
RUNS = LOCAL / "runs"
DEVICE = ROOT / "target/device"
PLUGIN = ROOT / "target/native-builds/on-adrenaline-native-res.suprx"
NATIVERES = "5c03e693327a610ec3e5d043643c4cb1ef32e53b"
COMPANION = Path(os.environ.get("GE_VITA_COMPANION") or ROOT.parent / "ge-vita-companion").resolve()
GAMES_STATE, GAMES_CONFIG = LOCAL / "games-session.json", LOCAL / "games.json"
GAMES_KEPT = LOCAL / "games-savestates.json"
GXM = Path(os.environ.get("GE_GXM") or ROOT.parent / "ge-gxm").resolve()
SESSION = LOCAL / "live-session.json"
NOT_RUN, BUSY = 4, 5
KEEP_RUNS, KEEP_BACKUPS = 10, 5
# How much worse a run may be by default, in percent: more than repeated runs of one build differ.
TOLERANCE = {"vita": 5, "vita3k": 30}

WORK = "ux0:data/agent-test"
TAI = "ur0:tai/config.txt"
SUPRX = "ur0:tai/gebench-nativeres.suprx"
PLUGINS = "ux0:pspemu/seplugins"
GAME = "ux0:pspemu/PSP/GAME/GEBENCH"
RECORDING = "ux0:data/nativeres/bench.tsv"
TAI_BLOCK = f"\n# ge-bench live session; tools/bench.py restore removes it\n*PSPEMUCFW\n{SUPRX}\n"
SCENES = {"fps60": 60, "fps30": 30, "fps20": 20, "mixed": None, "fallback": None, "heavy": None}


class Failure(Exception):
    def __init__(self, message, code=1, **details):
        super().__init__(message)
        self.code, self.details = code, details


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def say(text):
    """Progress. Standard output is only for the result."""
    print(text, file=sys.stderr, flush=True)


def short(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


@contextmanager
def exclusive():
    """One measurement at a time on this computer: they share the Vita and disturb each other."""
    with (Path(tempfile.gettempdir()) / "ge-bench.lock").open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Failure("another bench.py is measuring; try again later", BUSY)
        yield  # Closing the file releases the lock, also when this process is killed.


# --- programs on this computer ----------------------------------------------------------------

def linux(script, cwd=ROOT):
    """Run a shell script where the Unix toolchains are: here, or in WSL on Windows."""
    if os.name == "nt":
        if not shutil.which("wsl.exe"):
            raise Failure("building on Windows needs WSL", NOT_RUN)
        return subprocess.run(["wsl.exe", "--exec", "bash", "-lc", script], cwd=cwd, stdout=sys.stderr)
    return subprocess.run(["bash", "-lc", script], cwd=cwd, stdout=sys.stderr)


_ge_bench = None


def ge(*args, check=True):
    """Run the ge-bench CLI. Paths are passed relative to the repository, so they also work in WSL."""
    global _ge_bench
    if _ge_bench is None:
        native = shutil.which("cargo") is not None
        build = "cargo build --quiet --release --locked"
        done = subprocess.run(build.split(), cwd=ROOT, stdout=sys.stderr) if native else linux(build)
        if done.returncode:
            raise Failure("ge-bench does not build")
        if native:
            _ge_bench = [str(ROOT / "target/release" / ("ge-bench.exe" if os.name == "nt" else "ge-bench"))]
        else:
            _ge_bench = ["wsl.exe", "--", "target/release/ge-bench"]
    args = [Path(a).resolve().relative_to(ROOT).as_posix() if isinstance(a, Path) else str(a) for a in args]
    done = subprocess.run(_ge_bench + args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check and done.returncode:
        raise Failure(done.stderr.strip())
    return done


def new_run(name):
    path = RUNS / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    path.mkdir(parents=True)
    return path


def write_meta(path, **meta):
    path.write_text("ge-bench\t1\n" + "".join(f"meta\t{k}\t{v}\n" for k, v in meta.items()),
                    encoding="utf-8", newline="\n")


def finish(directory, **result):
    """Save what a run found for other programs, and return it."""
    result = {"run": directory.name, "directory": short(directory), **result}
    (directory / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    return result


def report(run, directory):
    (directory / "report.md").write_text(ge("report", run).stdout, encoding="utf-8", newline="\n")
    (directory / "summary.tsv").write_text(ge("summary", run).stdout, encoding="utf-8", newline="\n")


# --- the Vita ---------------------------------------------------------------------------------

def vita(*args, check=True, live=False, timeout=None, config=None):
    """Run one vitactl command. Only live sessions may write outside its configured directories."""
    tool = COMPANION / "tools/vitactl.py"
    if not tool.is_file():
        raise Failure("ge-vita-companion is not there; set GE_VITA_COMPANION", NOT_RUN)
    env = os.environ.copy()
    if live:
        env["VITACTL_CONFIG"] = str(live_config())
    elif config is not None:
        env["VITACTL_CONFIG"] = str(config)
    try:
        done = subprocess.run([sys.executable, str(tool), *map(str, args)], cwd=ROOT, env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    except subprocess.TimeoutExpired as error:
        raise Failure(f"vitactl {args[0]} timed out; device state may be unconfirmed", 3) from error
    try:
        result = json.loads(done.stdout)
    except ValueError:
        raise Failure(f"vitactl {args[0]}: {done.stderr.strip() or 'no answer'}")
    if check and done.returncode:
        raise Failure(f"vitactl {args[0]}: {result.get('error')}", done.returncode)
    return result


def live_config():
    """The owner's vitactl config plus exactly the files and the title a live session needs."""
    base = Path(os.environ.get("VITACTL_CONFIG") or COMPANION / "tools/vita-config.json")
    config = json.loads(base.read_text(encoding="utf-8")) if base.is_file() else {}
    roots = [TAI, SUPRX, GAME + "/", "ux0:data/nativeres/"]
    roots += [f"{PLUGINS}/{name}" for name in ("plugins.txt", "nativeres.prx", "gebench_boot.prx", "gebench.boot")]
    config["write_roots"] = config.get("write_roots", [WORK + "/"]) + roots
    config["allowed_titleids"] = config.get("allowed_titleids", ["VITACT001"]) + ["PSPEMUCFW"]
    path = LOCAL / "vitactl-live.json"
    LOCAL.mkdir(exist_ok=True)
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return path


def listing(path):
    return {e["name"].lower(): e for e in vita("ls", path, check=False).get("entries", [])}


def fetch(remote, local):
    """Download a file, or return None if it is not there (or still being written)."""
    result = vita("download", remote, local, check=False)
    if not result["ok"] and result["exit_code"] == NOT_RUN:
        raise Failure(result["error"], NOT_RUN)
    return Path(local).read_text(encoding="utf-8", errors="replace") if result["ok"] else None


def firmware_version(data):
    """The version in the header of a signed system module, such as 3.65."""
    info = struct.unpack_from("<Q", data, 0x38)[0] if data[:4] == b"SCE\0" and len(data) >= 0x40 else len(data)
    version = struct.unpack_from("<Q", data, info + 16)[0] >> 32 if info + 24 <= len(data) else 0
    if not 0x300 <= version <= 0x399:
        raise Failure("cannot tell the firmware version")
    return f"{version >> 8:x}.{version & 255:02x}"


def vita_env(reload=False):
    """Firmware and stock application clocks. With reload, taiHEN also reads its config again."""
    vpk = DEVICE / "envprobe.vpk"
    if not vpk.is_file():
        raise Failure("device helpers are not built: run bench.py build")
    log = LOCAL / "env.log"
    if reload:
        flag = LOCAL / "reload"
        flag.write_text("1\n")
        vita("mkdir", WORK)
        vita("upload", flag, f"{WORK}/ge-bench-env.reload")
    vita("run-app", "--vpk", vpk, "--replace", "--log", f"{WORK}/ge-bench-env.log", "--until", "^DONE",
         "--timeout", 60, "--interval", 1, "--out", log)
    vita("delete", f"{WORK}/ge-bench-env.log")
    text = log.read_text()
    if reload and "RELOAD rc=0" not in text:
        raise Failure("taiHEN did not reload its config")
    env = dict(re.findall(r"^ENV (\w+)=(\S+)", text, re.M))
    # HENkaku can report a spoofed version to applications. Signed system modules name the real one.
    module = LOCAL / "version.skprx"
    vita("download", "os0:kd/buserror.skprx", module)
    env["reported_firmware"], env["firmware"] = env["firmware"], firmware_version(module.read_bytes())
    if env["clocks_stable"] != "1":
        raise Failure("the Vita's clocks change by themselves")
    return env


def prepare_vita():
    """Make sure that the Vita is there, and that no interrupted session is left on it."""
    vita("status")
    if GAMES_STATE.is_file():
        raise Failure("a session of real games is not finished: run games again, or games-restore")
    if SESSION.is_file():
        say("Undoing an interrupted live session")
        restore()


# --- the emulator -----------------------------------------------------------------------------

def vita3k_pin():
    """The official build number and commit that ge-gxm pins. Results of other builds do not count."""
    script = GXM / "tools/vita3k.py"
    pin = dict(re.findall(r"^(BUILD|COMMIT) = '(\w+)'", script.read_text(encoding="utf-8"), re.M)) \
        if script.is_file() else {}
    if len(pin) != 2:
        raise Failure("no pinned Vita3K: ge-gxm with tools/vita3k.py is needed; set GE_GXM", NOT_RUN)
    return f"{pin['BUILD']}-{pin['COMMIT']}"


def vita3k_exe():
    """Let ge-gxm download and verify its pinned build, if it has not yet."""
    vita3k_pin()
    done = subprocess.run([sys.executable, "tools/vita3k.py"], cwd=GXM, stdout=subprocess.PIPE, text=True)
    if done.returncode:
        raise Failure("the pinned Vita3K is not available", NOT_RUN)
    return Path(done.stdout.splitlines()[-1])


def run_vita3k(vpk, title, log_name, until, stop_name, out, timeout=600):
    """Run a VPK in a disposable profile of our own, and save the app's log."""
    exe = vita3k_exe()
    profile = ROOT / f"target/vita3k-profile-{vita3k_pin()}"
    app, data = profile / "ux0/app" / title, profile / "ux0/data"
    shutil.rmtree(app, ignore_errors=True)
    data.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(vpk) as archive:
        archive.extractall(app)
    log, stop = data / log_name, data / stop_name
    log.unlink(missing_ok=True)
    stop.unlink(missing_ok=True)
    config = out.parent / "vita3k.yml"
    config.write_text(
        f"---\npref-path: {profile.as_posix()}/\ninitial-setup: true\nshow-welcome: false\n"
        "check-for-updates: false\nbackend-renderer: Vulkan\nresolution-multiplier: 1\n"
        "disable-surface-sync: false\nasync-pipeline-compilation: false\n...\n", encoding="utf-8")
    pattern, text = re.compile(until, re.M), ""
    with (out.parent / "vita3k.log").open("wb") as output:
        process = subprocess.Popen([str(exe), "--config-location", str(config), "--frontend", "sdl",
                                    "--installed-path", title], cwd=out.parent, stdout=output,
                                   stderr=subprocess.STDOUT, env=dict(os.environ, APPIMAGE_EXTRACT_AND_RUN="1"))
        try:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline and process.poll() is None and not pattern.search(text):
                time.sleep(0.5)
                text = log.read_text(errors="replace") if log.is_file() else ""
            stop.write_text("1\n")
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                pass  # Known: this emulator may not survive the app's shutdown.
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            stop.unlink(missing_ok=True)
    text = log.read_text(errors="replace") if log.is_file() else ""
    out.write_text(text, encoding="utf-8", newline="\n")
    if not pattern.search(text):
        raise Failure(f"the app did not finish in Vita3K; see {out.parent.relative_to(ROOT)}")


# --- ge-gxm conformance suite -----------------------------------------------------------------

def run_gxm_on_vita(vpk, out, settle):
    """Run the suite once. The stop file is there from the start, so the app exits as soon as it is
    done: the Vita suspends an app that stays idle, and it would then never see a later stop file."""
    log, stop = "ux0:data/gegpu0001.log", "ux0:data/gegpu0001.stop"
    flag = LOCAL / "stop"
    flag.write_text("stop\n")
    vita("delete", log)
    vita("install", vpk, "--replace")
    try:
        vita("upload", flag, stop)
        vita("launch", "GEGPU0001")
        # Quiet while the suite runs: polling would use the Vita's CPU, storage and Wi-Fi.
        time.sleep(settle)
        wait_for(log, out, r"^DONE ", 300, "the end of the suite")
    finally:
        vita("quit", "GEGPU0001", check=False)
        vita("delete", stop, check=False)
        vita("delete", log, check=False)
        vita("uninstall", "GEGPU0001")


def gxm_vpk(args):
    """The suite to measure and the commit it was built from."""
    def git(*command):
        return subprocess.run(["git", *command], cwd=GXM, capture_output=True, text=True).stdout.strip()
    vpk = (args.vpk or GXM / "build/vita/gecheck.vpk").resolve()
    if args.rebuild and linux("sh tools/build.sh", GXM).returncode:
        raise Failure("ge-gxm does not build")
    if not vpk.is_file():
        raise Failure("no gecheck.vpk: pass --rebuild or --vpk", NOT_RUN)
    if args.build:
        return vpk, args.build
    if not args.rebuild and (args.vpk or git("status", "--porcelain", "--untracked-files=no")
                             or vpk.stat().st_mtime < int(git("log", "-1", "--format=%ct") or 0)):
        raise Failure("cannot tell which ge-gxm commit the VPK was built from: pass --rebuild or --build SHA")
    return vpk, git("rev-parse", "HEAD")


def measure_gxm(platform, vpk, build, args):
    directory = new_run(f"gxm-{platform}")
    env = vita_env() if platform == "vita" else None
    logs = []
    for i in range(args.runs):
        log = directory / f"suite-{i + 1}.log"
        say(f"{platform}: suite {i + 1} of {args.runs}")
        if platform == "vita":
            run_gxm_on_vita(vpk, log, args.settle)
        else:
            run_vita3k(vpk, "GEGPU0001", "gegpu0001.log", r"^PRESENTED|^DONE", "gegpu0001.stop", log)
        logs.append(log)
    if env and vita_env() != env:
        raise Failure("the Vita's clocks changed during the measurement")
    clocks = {k: env[k] if env else "na" for k in ("cpu_mhz", "gpu_mhz", "bus_mhz")}
    files = {}
    for resolution in ("480x272", "960x544"):
        meta = directory / f"meta-{resolution}.tsv"
        write_meta(meta, build=build, variant="fork", package=sha256(vpk), platform=platform,
                   firmware=env["firmware"] if env else "na", **clocks, resolution=resolution,
                   settings="conformance", scene="ge-gxm-suite", warmup_ms=0, window_ms=0,
                   instrumentation="process-clock", source="ge-gxm-case", synthetic="true",
                   clock_policy="fixed" if env else "uncontrolled",
                   host="ps-vita;vitacompanion-loaded" if env else f"vita3k-{vita3k_pin()}-vulkan",
                   boundary="render-readback")
        parts = []
        for log in logs:
            part = directory / f"{log.stem}-{resolution}.tsv"
            ge("import", "ge-gxm", meta, log, part)
            parts.append(part)
        merged = directory / f"{resolution}.tsv"
        ge("merge", merged, *parts)
        files[resolution] = short(merged)
    report(directory / "960x544.tsv", directory)
    return finish(directory, platform=platform, ok=True, repetitions=args.runs, build=build,
                  package=sha256(vpk), files=files, env=env or {"emulator": vita3k_pin()})


def gxm(args):
    vpk, build = gxm_vpk(args)
    results, code = {}, 0
    for platform in ("vita", "vita3k") if args.on == "both" else (args.on,):
        try:
            if platform == "vita":
                prepare_vita()
            else:
                vita3k_exe()
            results[platform] = measure_gxm(platform, vpk, build, args)
        except Failure as error:
            # The other platform is still worth measuring.
            say(f"{platform}: {error}")
            results[platform] = {"ok": False, "exit_code": error.code, "error": str(error)}
            code = error.code if code in (0, NOT_RUN) else code
    result = {"platforms": results}
    if args.on == "both" and not code:
        for resolution in ("480x272", "960x544"):
            ge("parity", *(ROOT / results[p]["files"][resolution] for p in ("vita", "vita3k")))
        result["parity"] = True
    if code:
        raise Failure("; ".join(f"{p}: {r['error']}" for p, r in results.items() if not r["ok"]), code, **result)
    return result


# --- live NativeRes recordings ----------------------------------------------------------------

def restore(_args=None):
    """Undo everything the journal lists. Safe to repeat."""
    if not SESSION.is_file():
        return {"restored": False, "detail": "nothing to restore"}
    session = json.loads(SESSION.read_text(encoding="utf-8"))
    vita("status")
    vita("quit", "PSPEMUCFW", check=False, live=True)
    # The config first, so that it never names a file that is gone. Only our own lines are removed.
    current = LOCAL / "tai-current.txt"
    if fetch(TAI, current) is None:
        raise Failure("cannot read the taiHEN config")
    data, block = current.read_bytes(), TAI_BLOCK.encode()
    if block in data:
        current.write_bytes(data.replace(block, b""))
        vita("upload", current, TAI, live=True)
    for name, original in session["texts"].items():
        if original is None:
            vita("delete", f"{PLUGINS}/{name}", live=True)
        else:
            vita("upload", original, f"{PLUGINS}/{name}", live=True)
    for path in session["files"]:
        vita("delete", path, live=True)
    vita_env(reload=True)
    SESSION.unlink()
    say("The Vita is as it was before the session")
    return {"restored": True}


def install_live(env_source):
    """Put the recorder, the scene and the one-shot autoboot plugin on the Vita."""
    if listing("ux0:tai"):
        raise Failure("ux0:tai exists; only ur0:tai/config.txt is supported")
    backups = LOCAL / "vita-backup"
    backups.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=backups))
    config = backup / "tai-config.txt"
    if fetch(TAI, config) is None:
        raise Failure("cannot read ur0:tai/config.txt")
    original = config.read_bytes()
    if b"native-res" in original.lower() or b"nativeres" in original.lower():
        raise Failure("NativeRes is already in the taiHEN config; remove it first, or record with it by hand")
    plugins = listing(PLUGINS)
    if "epiplugins.txt" in plugins:
        raise Failure("EPIplugins.txt is in use; NativeRes supports only plugins.txt")
    taken = [n for n in ("nativeres.prx", "gebench_boot.prx") if n in plugins]
    if taken or listing(GAME) or listing("ux0:data/nativeres"):
        raise Failure("NativeRes or ge-bench files are already on the Vita; not touching them")
    saved = None
    if "plugins.txt" in plugins:
        saved = backup / "plugins.txt"
        if fetch(f"{PLUGINS}/plugins.txt", saved) is None:
            raise Failure("cannot read plugins.txt")
    # Journal before the first change, so that an interrupted session can be undone.
    files = [SUPRX, f"{PLUGINS}/gebench_boot.prx", f"{PLUGINS}/gebench.boot", f"{PLUGINS}/nativeres.prx"]
    files += [f"{GAME}/{n}" for n in ("EBOOT.PBP", "scene.txt", "scene.log")]
    files += [f"ux0:data/nativeres/{n}" for n in ("bench.tsv", "log.txt")]
    SESSION.write_text(json.dumps({"backup": str(backup), "files": files,
                                   "texts": {"plugins.txt": str(saved) if saved else None}}, indent=2),
                       encoding="utf-8")
    vita("upload", PLUGIN, SUPRX, live=True)
    vita("mkdir", GAME, live=True)
    vita("upload", DEVICE / "EBOOT.PBP", f"{GAME}/EBOOT.PBP", live=True)
    vita("upload", DEVICE / "gebench_boot.prx", f"{PLUGINS}/gebench_boot.prx", live=True)
    lines = backup / "plugins-new.txt"
    old = saved.read_bytes().rstrip(b"\r\n") + b"\n" if saved else b""
    lines.write_bytes(old + b"vsh, ms0:/seplugins/gebench_boot.prx, on\n")
    vita("upload", lines, f"{PLUGINS}/plugins.txt", live=True)
    changed = backup / "tai-config-new.txt"
    changed.write_bytes(original + TAI_BLOCK.encode())
    vita("upload", changed, TAI, live=True)
    return env_source(reload=True)


def set_variant(variant):
    """Switch the running setup to stock Adrenaline, NativeRes, or NativeRes with the recorder."""
    backup = Path(json.loads(SESSION.read_text(encoding="utf-8"))["backup"])
    vita("quit", "PSPEMUCFW", check=False, live=True)
    if variant == "stock":
        vita("upload", backup / "tai-config.txt", TAI, live=True)
        vita("delete", f"{PLUGINS}/nativeres.prx", live=True)
        vita("upload", backup / "plugins-new.txt", f"{PLUGINS}/plugins.txt", live=True)
    else:
        source = PLUGIN if variant == "recorder" else PLUGIN.with_name(PLUGIN.name.replace("on-", "off-", 1))
        vita("upload", source, SUPRX, live=True)
        vita("upload", backup / "tai-config-new.txt", TAI, live=True)
    vita_env(reload=True)


def start_scene(text, directory):
    small = directory / "input.txt"
    vita("quit", "PSPEMUCFW", check=False, live=True)
    for path in (RECORDING, "ux0:data/nativeres/log.txt", f"{GAME}/scene.log"):
        vita("delete", path, live=True)
    small.write_bytes(text.encode())
    vita("upload", small, f"{GAME}/scene.txt", live=True)
    small.write_bytes(b"ms0:/PSP/GAME/GEBENCH/EBOOT.PBP")
    vita("upload", small, f"{PLUGINS}/gebench.boot", live=True)
    small.unlink()
    vita("launch", "PSPEMUCFW", live=True)
    wait_for(f"{GAME}/scene.log", directory / "scene.log", r"^SCENE ", 90, "the scene")


def overhead(args):
    need_built(PLUGIN.with_name(PLUGIN.name.replace("on-", "off-", 1)))
    prepare_vita()
    directory = new_run(f"overhead-{args.scene}")
    results = {"stock": [], "nativeres": [], "recorder": []}
    try:
        install_live(vita_env)
        # Forwards, then backwards, so that a slow drift affects all three alike.
        for i, variant in enumerate([*results, *reversed(results)]):
            own = directory / f"{i + 1}-{variant}"
            own.mkdir()
            set_variant(variant)
            try:
                start_scene(f"{args.scene} observe", own)
                time.sleep(50)  # no traffic until the scene has timed itself
                text = wait_for(f"{GAME}/scene.log", own / "scene.log", r"^OBSERVED ", 45, "the scene's own timing")
            finally:
                native = fetch("ux0:data/nativeres/log.txt", own / "nativeres-log.txt")
                vita("quit", "PSPEMUCFW", check=False, live=True)
            if (variant != "stock") != ("PSP side running" in (native or "")):
                raise Failure(f"{variant}: NativeRes was not in the expected state")
            frames, vblanks, draw = map(int, re.search(r"frames=(\d+) vblanks=(\d+) draw_us=(\d+)", text).groups())
            results[variant].append((frames * 60000 / 1001 / vblanks, draw / 1000))
            say(f"{variant}: {results[variant][-1][0]:.2f} fps, {results[variant][-1][1]:.3f} ms to draw")
    finally:
        restore()
    base = statistics.mean(draw for _, draw in results["stock"])
    lines = [f"# Overhead, scene {args.scene}", "", "Timed by the scene itself on the PSP side, from second 31 to 51.",
             "", "| Setup | Game fps | Draw time, ms | Against stock |", "|---|---|---|---:|"]
    for variant, values in results.items():
        mean = statistics.mean(draw for _, draw in values)
        lines.append(f"| {variant} | {', '.join(f'{fps:.2f}' for fps, _ in values)} | "
                     f"{', '.join(f'{draw:.3f}' for _, draw in values)} | {100 * (mean / base - 1):+.2f}% |")
    (directory / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return finish(directory, platform="vita", ok=True, scene=args.scene, package=sha256(PLUGIN), setups={
        variant: {"game_fps": [round(fps, 3) for fps, _ in values], "draw_ms": [draw for _, draw in values],
                  "percent_vs_stock": round(100 * (statistics.mean(draw for _, draw in values) / base - 1), 3)}
        for variant, values in results.items()})


def wait_for(remote, local, pattern, timeout, what):
    deadline = time.monotonic() + timeout
    while True:
        text = fetch(remote, local)
        if text and re.search(pattern, text, re.M):
            return text
        if time.monotonic() >= deadline:
            raise Failure(f"{what} did not appear within {timeout} s; see {Path(local).parent.relative_to(ROOT)}")
        time.sleep(1)


def record(scene, directory, env):
    try:
        start_scene(scene, directory)
        # The rest of the warm-up and the sample must not see any traffic.
        time.sleep(61)
        scene_log = wait_for(f"{GAME}/scene.log", directory / "scene.log", r"^DONE ", 60, "the end of the scene")
        raw = wait_for(RECORDING, directory / "bench.tsv", r"^gb1\t(end|error)\t", 60, "the recording")
    finally:
        # Also after a failure: whatever was recorded shows how far it got.
        fetch(RECORDING, directory / "bench.tsv")
        fetch(f"{GAME}/scene.log", directory / "scene.log")
        fetch("ux0:data/nativeres/log.txt", directory / "nativeres-log.txt")
        vita("quit", "PSPEMUCFW", check=False, live=True)
    clocks = {k: low for k, low, _ in re.findall(r"^env\t(\w+)\t(\d+)\t(\d+)$", raw, re.M)}
    psp = " ".join(re.findall(r"psp_\w+=\d+", scene_log))
    meta = directory / "meta.tsv"
    write_meta(meta, build=NATIVERES, variant="fork", package=sha256(PLUGIN), platform="vita",
               firmware=env["firmware"], **clocks, resolution="960x544",
               settings="nativeres-defaults;" + psp.replace(" ", ";"), scene=f"gebench-{scene}-v1",
               warmup_ms=30000, window_ms=30000, instrumentation="bench-measure;gpu-drain=off",
               source="nativeres-gb1", synthetic="true", clock_policy="fixed",
               host="ps-vita;vitacompanion-loaded", boundary="display-setbuf", patch="nativeres-measure-v2")
    run = directory / "run.tsv"
    if re.search(r"^gb1\terror", raw, re.M):
        raise Failure(f"{scene}: the recorder lost events or frames, so this recording is invalid")
    ge("import", "live", meta, directory / "bench.tsv", run)
    report(run, directory)
    values = dict(re.findall(r"^aggregate\t(\S+)\t(\S+)", (directory / "summary.tsv").read_text(), re.M))
    expected, fps = SCENES[scene], float(values["game.interval_fps"])
    good = not expected or abs(fps - expected) <= 0.02 * expected
    result = finish(directory, platform="vita", ok=good, scene=scene, build=NATIVERES, package=sha256(PLUGIN),
                    files={"960x544": short(run)}, env={"firmware": env["firmware"], **clocks},
                    game_fps=round(fps, 3), native_fps=round(float(values.get("native.interval_fps", 0)), 3),
                    repeats=int(values.get("repeat.total", 0)), fallbacks=int(values.get("fallback.total", 0)))
    say(f"{scene}: game {result['game_fps']} fps, native {result['native_fps']} fps")
    if not good:
        raise Failure(f"{scene} should run at {expected} fps, not {fps:.2f}")
    return result


def need_built(*paths):
    for path in (PLUGIN, DEVICE / "EBOOT.PBP", DEVICE / "gebench_boot.prx", DEVICE / "envprobe.vpk", *paths):
        if not path.is_file():
            raise Failure("not built: run bench.py build")


def live(args):
    need_built()
    prepare_vita()
    recordings = []
    try:
        env = install_live(vita_env)
        for scene in args.scene or ["fps60"]:
            for _ in range(args.runs):
                recordings.append(record(scene, new_run(f"live-{scene}"), env))
    except Failure as error:
        error.details["recordings"] = recordings
        raise
    finally:
        restore()
    return {"recordings": recordings}


def game_books():
    return {path.stem: path for path in sorted((ROOT / "playbooks").glob("*.json"))}


def game_config():
    path = LOCAL / "gameplay-config.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError as error:
        raise Failure("invalid local/gameplay-config.json", 2) from error
    if not isinstance(value, dict) or any(key not in game_books() or not isinstance(title, str)
                                          or not re.fullmatch(r"[A-Z0-9]{9}", title)
                                          for key, title in value.items()):
        raise Failure("gameplay-config.json must map bundled playbook names to installed title IDs", 2)
    return value


CADENCE_LIST = f"{PLUGINS}/plugins.txt"
CADENCE_PRX = f"{PLUGINS}/gebench_cadence.prx"
CADENCE_FILES = {ext: f"{PLUGINS}/gebench-cadence.{ext}" for ext in ("arm", "ready", "tsv")}
CADENCE_LINE = b"game, ms0:/seplugins/gebench_cadence.prx, on"


def cadence_device(directory, *args, **kwargs):
    return vita(*args, config=directory / "transport.json", timeout=20, **kwargs)


def direct_launch(title, path=None):
    base = Path(os.environ.get("VITACTL_CONFIG") or COMPANION / "tools/vita-config.json").resolve()
    config = json.loads(base.read_text(encoding="utf-8")) if base.is_file() else {}
    config["write_roots"] = [*config.get("write_roots", [WORK + "/"]), CADENCE_LIST,
        f"{PLUGINS}/vitactl_psp.prx", *(f"{PLUGINS}/vitactl-psp.{n}" for n in ("request", "claimed", "status"))]
    config["allowed_titleids"] = [*config.get("allowed_titleids", ["VITACT001"]), "PSPEMUCFW"]
    LOCAL.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="direct-", dir=LOCAL) as scratch:
        transport = Path(scratch) / "transport.json"
        transport.write_text(json.dumps(config), encoding="utf-8")
        target = ("--path", path) if path else ("--bubble", title)
        return vita("psp-launch", *target, "--idle", config=transport)


def cadence_setup(args):
    directory = LOCAL / "cadence-deployment"
    journal = directory / "pending"
    plugin = DEVICE / "gebench_cadence.prx"
    if not args.idle:
        raise Failure("close Adrenaline normally and confirm idle LiveArea with --idle", 2)
    if SESSION.is_file():
        raise Failure("a synthetic session is active")
    vita("status", timeout=15)
    directory.mkdir(parents=True, exist_ok=True)

    def get(remote, name="remote.bin"):
        path = directory / name
        result = vita("download", remote, path, timeout=20, check=False)
        if result["ok"]:
            return path.read_bytes()
        if result.get("error", "").startswith("Remote file does not exist:"):
            return None
        raise Failure(f"download: {result.get('error')}", result["exit_code"])

    if args.remove:
        if not journal.is_file():
            return {"restored": False}
        original = (directory / "original.txt").read_bytes()
        changed = (directory / "instrumented.txt").read_bytes()
        current = get(CADENCE_LIST)
        if current not in (original, changed):
            raise Failure("PSP plugin list changed independently; original and instrumented copies are private")
        module = get(CADENCE_PRX)
        if module is not None and hashlib.sha256(module).hexdigest() != journal.read_text():
            raise Failure("the deployed sampler has been replaced; refusing to remove it")
        if current == changed:
            cadence_device(directory, "upload", directory / "original.txt", CADENCE_LIST)
        for path in (CADENCE_PRX, *CADENCE_FILES.values()):
            cadence_device(directory, "delete", path)
        if get(CADENCE_LIST) != original or any(get(path) is not None for path in (CADENCE_PRX, *CADENCE_FILES.values())):
            raise Failure("sampler cleanup did not verify")
        journal.unlink()
        (directory / "transport.json").unlink()
        return {"restored": True}

    if journal.exists() or not plugin.is_file():
        raise Failure("remove the pending sampler first, or build it with device/build.sh", 2)
    original = get(CADENCE_LIST)
    tai = get(TAI)
    others = [get(f"{PLUGINS}/{name}") for name in ("game.txt", "vsh.txt", "epiplugins.txt")]
    if (original is None or tai is None or others[-1] is not None or any(
            b"nativeres" in (text or b"").lower() or b"native-res" in (text or b"").lower()
            for text in (original, tai, *others))):
        raise Failure("expected the stock PSP profile and an existing plugins.txt")
    if any(get(path) is not None for path in (CADENCE_PRX, *CADENCE_FILES.values())):
        raise Failure("sampler paths already exist; refusing to overwrite them")
    newline = b"\r\n" if b"\r\n" in original else b"\n"
    changed = original + (newline if original and not original.endswith(b"\n") else b"") + CADENCE_LINE + newline
    (directory / "original.txt").write_bytes(original)
    (directory / "instrumented.txt").write_bytes(changed)
    base = Path(os.environ.get("VITACTL_CONFIG") or COMPANION / "tools/vita-config.json").resolve()
    config = json.loads(base.read_text(encoding="utf-8")) if base.is_file() else {}
    config["write_roots"] = [*config.get("write_roots", [WORK + "/"]), CADENCE_LIST, CADENCE_PRX,
                             *CADENCE_FILES.values()]
    (directory / "transport.json").write_text(json.dumps(config), encoding="utf-8")
    digest = sha256(plugin)
    journal.write_text(digest)
    cadence_device(directory, "upload", plugin, CADENCE_PRX)
    if get(CADENCE_LIST) != original:
        raise Failure("PSP plugin list changed during deployment")
    cadence_device(directory, "upload", directory / "instrumented.txt", CADENCE_LIST)
    if get(CADENCE_LIST) != changed or get(CADENCE_PRX) != plugin.read_bytes():
        raise Failure("sampler deployment did not verify")
    return {"sampler_sha256": digest, "installed": True}


def cadence_action(steps):
    actions = [step for step in steps if step.get("ms") == 10000 and step.get("target")]
    if len(actions) == 1:
        step = actions[0]
        if step["target"] == "left-stick" and step["axes"] == [128, 255]:
            return step, "y"
        if step["target"] == "cross":
            return step, "x"
    raise Failure("cadence needs exactly one supported ten-second primary hold", 2)


class CadenceTrial:
    def __init__(self, directory, action):
        self.trial = directory
        self.deployment = LOCAL / "cadence-deployment"
        self.step, self.mode = action
        self.token = secrets.token_hex(8)
        if not (self.deployment / "pending").is_file():
            raise Failure("install the PSP sampler first with cadence-setup --idle", NOT_RUN)

    def poll(self, ext, name, seconds, accept):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            path = self.trial / name
            result = vita("download", CADENCE_FILES[ext], path, timeout=10, check=False)
            if result["ok"]:
                text = path.read_text(encoding="utf-8")
                if accept(text):
                    return text
            elif not (result.get("error", "").startswith("Remote file does not exist:") or
                      re.fullmatch(r"Downloaded \d+ bytes but the Vita reported \d+", result.get("error", ""))):
                raise Failure(f"PSP sampler: {result.get('error')}", result["exit_code"])
            time.sleep(.25)
        raise Failure(f"no fresh PSP sampler {ext}; verify the sampler loaded and saw the hold", 3)

    def before_action(self, step):
        if step is not self.step:
            return
        arm = self.trial / "psp-arm.txt"
        arm.write_bytes(f"{self.token} {self.mode}\n".encode())
        cadence_device(self.deployment, "upload", arm, CADENCE_FILES["arm"])
        self.poll("ready", "psp-ready.tsv", 8, lambda text: text == f"pc1\tready\t{self.token}\t{self.mode}\n")

    def collect(self):
        import psp_cadence
        start = f"pc1\tstart\t{self.token}\t{self.mode}\n"
        text = self.poll("tsv", "psp-cadence.tsv", 24,
                         lambda t: t.startswith(start) and t.splitlines()[-1].startswith("pc1\tend\t"))
        try:
            return psp_cadence.summarize(text, self.token, self.mode)
        except ValueError as error:
            raise Failure(f"PSP sampler: {error}") from error


def gameplay_all(args):
    config = game_config()
    if not config:
        raise Failure("configure at least one bubble in local/gameplay-config.json", 2)
    completed = []
    for book, title in config.items():
        say(f"Confirm {book}: idle unlocked LiveArea, previous title closed (type yes):")
        if input().strip() != "yes":
            raise Failure("operator stopped the series", trials=completed)
        try:
            completed.append(gameplay(argparse.Namespace(playbook=book, titleid=title, check=False,
                idle=True, live_meta=None, supervised=True, calibrate=False, attach=None, through=None,
                cadence=False, keep_open=False, direct=False, psp_path=None)))
        except Failure as error:
            error.details["completed_trials"] = completed
            raise
    return {"trials": completed}


def gameplay_compare(args):
    paths = []
    trials = []
    for name in (args.before, args.after):
        if not re.fullmatch(r"trial-[a-zA-Z0-9_]+", name):
            raise Failure("expected a gameplay trial name", 2)
        directory = LOCAL / "gameplay" / name
        trial = json.loads((directory / "result.json").read_text(encoding="utf-8"))
        if not trial.get("ok") or not trial.get("checkpoints_verified") or not trial.get("recording_sha256"):
            raise Failure("both trials need a full playbook and a valid recorder export", 2)
        paths.append(directory / "run.tsv")
        trials.append(trial)
    keys = ("game", "sfo_sha256", "playbook_sha256", "mode", "launch_path", "service")
    if any(not trials[0].get(key) or trials[0][key] != trials[1].get(key) for key in keys):
        raise Failure("game, playbook, launch path or observation conditions differ", 2)
    if trials[0].get("configured_path_sha256") != trials[1].get("configured_path_sha256"):
        raise Failure("explicit PSP paths differ", 2)
    return {"performance_scope": "recorder-window-only; not synchronized to playbook",
            "report": ge("report", *paths).stdout}


def gameplay(args):
    import playbook

    try:
        source = game_books().get(str(args.playbook), Path(args.playbook))
        raw_book = source.read_bytes()
        book = playbook.validate(json.loads(raw_book))
        if args.psp_path and (not args.direct or args.titleid):
            raise Failure("--psp-path requires --direct and replaces --titleid", 2)
        titleid = "PSPEMUCFW" if args.psp_path else args.titleid or game_config().get(source.stem)
        if not titleid:
            raise Failure("pass --titleid or configure the bubble in local/gameplay-config.json", 2)
        steps = book["steps"]
        labels = {step["checkpoint"]: i for i, step in enumerate(steps) if "checkpoint" in step}
        first = labels[args.attach] if args.attach else 0
        last = labels[args.through] if args.through else len(steps) - 1
        if first > last:
            raise Failure("the stop checkpoint precedes the attach checkpoint", 2)
        if args.attach:
            if not (args.supervised or args.calibrate) or args.idle or args.live_meta or args.direct:
                raise Failure("attach requires a supervised operator, without --idle or --live-meta", 2)
            steps = [{k: v for k, v in step.items() if k != "not_before_ms"} for step in steps]
        if args.through and args.live_meta:
            raise Failure("a checkpoint test cannot collect a full trial export", 2)
        book = playbook.validate({**book, "steps": steps[first:last + 1]})
        cadence_trial = None
        if args.cadence:
            if args.live_meta:
                raise Failure("measure stock cadence and GB1 in separate trials", 2)
            cadence_trial = cadence_action(book["steps"])
    except KeyError as error:
        raise Failure(f"unknown checkpoint: {error.args[0]}", 2) from error
    except (OSError, ValueError, playbook.PlaybookError) as error:
        raise Failure(str(error), 2) from error
    def device(*command, **kwargs):
        if args.direct and command[0] == "launch":
            return direct_launch(command[1], args.psp_path)
        return vita(*command, timeout=25, **kwargs)

    device("status")
    version = device("version")["response"]
    title = device("app-info", titleid)
    requirements = []
    if version != "vitacompanion 1.12":
        requirements.append("timed input has been reviewed for VitaCompanion 1.12 only")
    if not title["launch_allowed"] and not args.psp_path:
        requirements.append("title is outside the configured VitaCompanion allowlist")
    if SESSION.is_file():
        requirements.append("a synthetic session journal exists; inspect it before running gameplay")
    if args.direct and not (COMPANION / "psp/launcher/vitactl_psp.prx").is_file():
        requirements.append("build the companion PSP launch helper first")
    if args.check:
        return {"game": book["game"], "ready": not requirements, "requirements": requirements,
                "service": version}
    if not (args.idle or args.attach):
        raise Failure("confirm the Vita is at an idle, unlocked LiveArea with --idle", 2)
    if requirements:
        raise Failure("; ".join(requirements), NOT_RUN)

    runs = LOCAL / "gameplay"
    runs.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="trial-", dir=runs))
    (directory / "playbook.json").write_bytes(raw_book)
    trial = {"game": book["game"], "titleid": title["titleid"], "sfo_sha256": title["sfo_sha256"],
             "service": version, "performance_scope": "unavailable", "source_resolution_verified": False,
             "mode": "calibration" if args.calibrate else "assisted" if args.supervised else "external-observer",
             "launch_path": "operator-attached" if args.attach else "regular-adrenaline" if args.direct else "dedicated-bubble",
             "playbook_sha256": sha256(directory / "playbook.json")}
    if args.psp_path:
        trial["configured_path_sha256"] = hashlib.sha256(args.psp_path.encode()).hexdigest()
    sampler = CadenceTrial(directory, cadence_trial) if cadence_trial else None

    def recorder(destination):
        result = device("download", RECORDING, destination, check=False)
        if result["ok"]:
            return result["sha256"]
        if result.get("error", "").startswith("Remote file does not exist:"):
            return None
        raise Failure(f"download: {result.get('error')}", result["exit_code"])

    metadata = directory / "meta.tsv"
    previous = None
    if args.live_meta:
        metadata.write_bytes(args.live_meta.read_bytes())
        previous = recorder(directory / "previous-bench.tsv")

    def collect():
        if sampler:
            trial["psp_cadence"] = sampler.collect()
            trial["performance_scope"] = trial["psp_cadence"]["scope"]
        if not args.live_meta:
            return
        raw = directory / "bench.tsv"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            digest = recorder(raw)
            if digest and digest != previous and re.search(rb"^gb1\t(?:end|error)\t", raw.read_bytes(), re.M):
                trial["recording_sha256"] = digest
                return
            time.sleep(1)
        raise Failure("no fresh, completed live recording", 3)

    say(f"Private trial: {directory}")
    if args.attach:
        say("Attached trial: the game will be left open for manual exit.")
    observer = playbook.SupervisedObserver(directory, say) if args.supervised or args.calibrate else None
    with (directory / "timeline.jsonl").open("w", encoding="utf-8") as timeline:
        def log(event):
            timeline.write(json.dumps(event) + "\n")
            timeline.flush()
            if observer:
                observer.request(event)
            else:
                playbook.file_observer(directory, say, event)

        def interrupted(_signum, _frame):
            raise KeyboardInterrupt

        old_handler = signal.signal(signal.SIGTERM, interrupted)
        try:
            observe = observer.observe if observer else lambda name: playbook.observed(directory, name, details=True)
            playbook.execute(book, title["titleid"], device, observe, log, collect, attach=bool(args.attach),
                             keep_open=args.keep_open or args.cadence or args.direct,
                             before_action=sampler.before_action if sampler else lambda _: None)
            if args.live_meta:
                run = directory / "run.tsv"
                ge("import", "live", metadata, directory / "bench.tsv", run)
                report(run, directory)
                trial["performance_scope"] = "recorder-window-only; not synchronized to playbook"
                # The recorder classifies the picture at setbuf. A native-size
                # Vita output buffer alone says nothing about the render source.
                counts = Counter(re.findall(rb"^gb1\t(native|repeat|fallback)\t", (directory / "bench.tsv").read_bytes(), re.M))
                trial["setbuf_source_counts"] = {key.decode(): counts[key] for key in (b"native", b"repeat", b"fallback")}
        except (Failure, playbook.PlaybookError, KeyboardInterrupt) as error:
            message = str(error) or "gameplay interrupted"
            finish(directory, **trial, ok=False, error=message)
            raise Failure(message, getattr(error, "code", 1), directory=short(directory)) from error
        finally:
            signal.signal(signal.SIGTERM, old_handler)
    return finish(directory, **trial, ok=True, checkpoints_verified=not (args.attach or args.through))


# --- real games, unattended -------------------------------------------------------------------

def games_config():
    """The owner's private choices: which plugins and games there are, and whether the Vita may be restarted."""
    try:
        config = json.loads(GAMES_CONFIG.read_text(encoding="utf-8"))
        known = set(config) <= {"auto_restart", "savestates", "profiles", "games"}
        profiles, chosen = config["profiles"], config["games"]
        if not (known and isinstance(config.get("auto_restart", False), bool)
                and isinstance(config.get("savestates", True), bool) and "stock" in profiles
                and not profiles["stock"] and set(chosen) <= set(game_books()) and chosen
                and all(set(p) <= {"plugin", "psp_side", "recorder", "frames"} for p in profiles.values())
                and all(set(g) <= {"launch", "path", "route", "look_s", "still_s"}
                        and g.get("still_s", 0) in range(0, 61) for g in chosen.values())):
            raise ValueError("unexpected contents")
        for game in chosen.values():
            if type(game.get("look_s", 0)) is not int or not 0 <= game.get("look_s", 0) <= 600:
                raise ValueError("look_s is a whole number of seconds up to 600")
            if game.get("launch", "xmb") not in ("xmb", "helper") or (game.get("launch") == "helper" and "path" not in game):
                raise ValueError("launch is xmb, or helper with a path")
    except FileNotFoundError as error:
        raise Failure("write local/games.json first; see docs/real-games.md", 2) from error
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise Failure(f"local/games.json: {error}", 2) from error
    return config


def games_transport(config):
    """The owner's vitactl config plus exactly what such a session changes."""
    import games
    base = Path(os.environ.get("VITACTL_CONFIG") or COMPANION / "tools/vita-config.json")
    own = json.loads(base.read_text(encoding="utf-8")) if base.is_file() else {}
    own["write_roots"] = [*own.get("write_roots", [WORK + "/"]), *games.WRITE_ROOTS, f"{PLUGINS}/vitactl_psp.prx",
                          *(f"{PLUGINS}/vitactl-psp.{n}" for n in ("request", "claimed", "status"))]
    own["allowed_titleids"] = [*own.get("allowed_titleids", ["VITACT001"]), "PSPEMUCFW"]
    own["allowed_psp_paths"] = [g["path"] for g in config["games"].values() if "path" in g]
    LOCAL.mkdir(exist_ok=True)
    path = LOCAL / "vitactl-games.json"
    path.write_text(json.dumps(own, indent=2), encoding="utf-8")
    return path


def games_tools(config):
    """The console, the pictures and the installer, all bound to this Vita."""
    import games
    transport = games_transport(config)
    console = games.Console(lambda *a, timeout: vita(*a, timeout=timeout, config=transport), LOCAL / "games-scratch",
                            auto_restart=config.get("auto_restart", False), say=say)
    return console, games.References(LOCAL / "references")


def games_setup(console, state):
    import games

    def save(deployment):
        state["deployment"] = deployment
        save_games(state)
    return games.Setup(console, DEVICE / "gebench_guard.suprx", lambda: vita_env(reload=True), save)


def kept_states():
    return json.loads(GAMES_KEPT.read_text(encoding="utf-8")) if GAMES_KEPT.is_file() else {}


def state_key(identity, game, profile):
    """Builds with the same PSP side share a save state, and with it the same scene."""
    side = identity.get("psp_sides", {}).get(profile)
    return f"{game}/psp-{side[:12]}" if side else f"{game}/{profile}"


def made_with(identity):
    """A save state is only valid for the playbook and the plugin, or its PSP side if that is known, that made it."""
    return {state_key(identity, game, profile): [identity.get("psp_sides", {}).get(profile) or identity["packages"].get(profile),
                                                 identity["playbooks"][game]]
            for game in identity["games"] for profile in identity["profiles"]}


def keep_states(state):
    """Leave the working save states on the Vita for later sessions; the others are deleted with the rest."""
    kept, valid = kept_states(), made_with(state["identity"])
    for key in valid:
        kept.pop(key, None)
    for key, slot in state["savestates"].items():
        if slot != "failed":
            kept[key] = {"slot": slot, "made_with": valid[key]}
    staying = {entry["slot"] for entry in kept.values()}
    state["deployment"]["slots"] = [slot for slot in state["deployment"]["slots"] if slot not in staying]
    save_games(state)  # before the note below: a state is never forgotten, at worst deleted
    GAMES_KEPT.write_text(json.dumps(kept, indent=2), encoding="utf-8")


def save_games(state):
    temporary = GAMES_STATE.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
    temporary.replace(GAMES_STATE)


def games_missing(config, chosen, profiles, references, learning=False, launch_only=False):
    """What has to be there before anything is started."""
    import games
    missing = [f"{p.name}: run bench.py build" for p in (DEVICE / "gebench_guard.suprx", DEVICE / "envprobe.vpk")
               if not p.is_file()]
    for name in profiles:
        plugin = config["profiles"][name].get("plugin")
        if name != "stock" and not (plugin and Path(plugin).is_file()):
            missing.append(f"plugin of the profile {name}")
        side = config["profiles"][name].get("psp_side")
        if side and not Path(side).is_file():
            missing.append(f"PSP side of the profile {name}")
    for name in () if learning else chosen:
        game, wanted = config["games"][name], []
        if game.get("launch", "xmb") == "xmb":
            wanted = [s.get("see") or s.get("seek") for s in game.get("route", games.XMB_ROUTE) if "press" not in s or "seek" in s]
        steps = [s for s in json.loads(game_books()[name].read_bytes())["steps"] if "checkpoint" in s and "judge" not in s]
        wanted += [f"GAME/{s['checkpoint']}" for s in steps[:1 if launch_only else None]]
        missing += [f"picture of {w}: run games-learn {name}" for w in (w.replace("GAME/", f"{name}/") for w in wanted)
                    if not references.of(w)]
    return missing


def games_check(_args):
    """Everything that can be known without touching the Vita's files."""
    config = games_config()
    console, references = games_tools(config)
    missing = games_missing(config, config["games"], config["profiles"], references)
    online = console.answers(0)
    if online and vita("version")["response"] != "vitacompanion 1.12":
        missing.append("timed input has been tried with VitaCompanion 1.12 only")
    return {"ready": online and not missing, "vita_online": online, "missing": missing,
            "auto_restart": console.auto_restart, "unfinished_session": GAMES_STATE.is_file()}


def games_command(args):
    """Measure or launch-test the chosen games in the chosen setups. Continues an interrupted session."""
    import games
    config = games_config()
    learning, launch_only = args.command == "games-learn", args.command == "launch-test"
    chosen, profiles = args.game or list(config["games"]), args.profile or (["stock"] if learning else list(config["profiles"]))
    if not set(chosen) <= set(config["games"]) or not set(profiles) <= set(config["profiles"]):
        raise Failure("that game or profile is not in local/games.json", 2)
    console, references = games_tools(config)
    missing = games_missing(config, chosen, profiles, references, learning, launch_only)
    if missing:
        raise Failure("not ready: " + "; ".join(missing), NOT_RUN, missing=missing)
    identity = {"command": args.command, "games": chosen, "profiles": profiles, "runs": args.runs,
                "savestates": config.get("savestates", True), "launches": {name: config["games"][name] for name in chosen},
                "packages": {n: sha256(config["profiles"][n]["plugin"]) for n in profiles if n != "stock"},
                "psp_sides": {n: sha256(config["profiles"][n]["psp_side"]) for n in profiles if "psp_side" in config["profiles"][n]},
                "playbooks": {n: sha256(game_books()[n]) for n in chosen}}
    if GAMES_STATE.is_file():
        state = json.loads(GAMES_STATE.read_text(encoding="utf-8"))
        if state["identity"] != identity:
            raise Failure("another session is not finished: repeat its command, or run games-restore", 2,
                          unfinished=state["identity"])
        say(f"Continuing after {len(state['results'])} of {len(state['plan'])} trials")
        vita("status")
    else:
        prepare_vita()
        state = {"identity": identity, "run": new_run(args.command).name, "deployment": None, "results": [], "env": {}, "savestates": {},
                 "plan": games.order(chosen, profiles, args.runs)}
        save_games(state)
    directory = RUNS / state["run"]
    setup = games_setup(console, state)

    def use(profile):
        say(f"Setup: {profile}")
        state["env"][profile] = setup.use(config["profiles"][profile].get("plugin"))
        save_games(state)

    def run_one(item):
        own = directory / f"{len(state['results']) + 1:02}-{item['game']}-{item['profile']}"
        say(f"{item['game']}, {item['profile']}, run {item['run']}")
        watch = (console, references, item["game"], own)
        watcher = games.Teacher(*watch, say=say) if learning else games.Watcher(*watch)
        book, key = playbook_of(item["game"]), state_key(identity, item["game"], item["profile"])

        def note(slot):
            state["savestates"][key] = slot
            save_games(state)
        shortcut = games.Shortcut(lambda: setup.free_slot(state["deployment"]), note, state["savestates"].get(key)) \
            if config.get("savestates", True) and not learning else None
        result = games.trial(console, watcher, book, config["games"][item["game"]], config["profiles"][item["profile"]],
                             own, launch_only=launch_only, shortcut=shortcut)
        say(f"  {result['outcome']}" + (f": {result['error']}" if "error" in result else ""))
        return result

    try:
        if state["deployment"] is None:
            setup.begin(LOCAL / "vita-backup" / state["run"])
            if identity["savestates"] and args.command == "games":
                use_kept, outdated = games.split_states(kept_states(), made_with(identity), console.names(games.STATES))
                state["savestates"] = use_kept
                # Ours either way: one that fails to load is deleted at the end as well.
                state["deployment"]["slots"] = [*use_kept.values(), *outdated]
                save_games(state)
        else:
            console.close()
        results = games.session(state, lambda: save_games(state), run_one, use)
        keep_states(state)
        setup.end(state["deployment"])
    except games.NeedsPerson as error:
        raise Failure(str(error), NOT_RUN, run=state["run"], done=len(state["results"]), planned=len(state["plan"]),
                      continues=True) from error
    except games.GameError as error:
        if state["deployment"] is None:  # refused before anything was changed
            GAMES_STATE.unlink()
            raise Failure(str(error), error.code) from error
        raise Failure(f"{error}. The Vita still has the test plugins: run the command again, or games-restore",
                      error.code, run=state["run"]) from error
    GAMES_STATE.unlink()
    summary = games.summarize(results)
    (directory / "report.md").write_text(games.markdown(summary), encoding="utf-8", newline="\n")
    good = all(r["outcome"] == games.PASSED for r in results)
    result = finish(directory, platform="vita", ok=good, identity=identity, env=state["env"], summary=summary,
                    trials=results, report=short(directory / "report.md"))
    if not good:
        raise Failure("some trials did not pass; see outcomes", 1, run=directory.name, summary=summary,
                      report=result["report"])
    return {"run": directory.name, "summary": summary, "report": result["report"]}


def playbook_of(name):
    import playbook
    return playbook.validate(json.loads(game_books()[name].read_bytes()))


def games_restore(args):
    """Take everything of an unfinished session off the Vita, and forget the session."""
    import games
    if args.savestates and GAMES_KEPT.is_file():
        vita("status")
        console, _ = games_tools(games_config())
        try:
            console.delete(*(f"{games.STATES}/STATE{entry['slot']}.BIN" for entry in kept_states().values()))
        except games.GameError as error:
            raise Failure(str(error), error.code) from error
        GAMES_KEPT.unlink()
    if not GAMES_STATE.is_file():
        return {"restored": False, "detail": "no unfinished session"}
    state = json.loads(GAMES_STATE.read_text(encoding="utf-8"))
    vita("status")
    if state["deployment"]:
        kept = {entry["slot"] for entry in kept_states().values()}
        state["deployment"]["slots"] = [slot for slot in state["deployment"]["slots"] if slot not in kept]
        console, _ = games_tools(games_config())
        try:
            console.close()
            games_setup(console, state).end(state["deployment"])
        except games.GameError as error:
            raise Failure(str(error), error.code) from error
    GAMES_STATE.unlink()
    return {"restored": True, "finished_trials": len(state["results"]), "run": state["run"]}


# --- results ----------------------------------------------------------------------------------

def stored_runs():
    """Every run, newest first."""
    found = []
    for path in sorted(RUNS.glob("*"), reverse=True) if RUNS.is_dir() else []:
        name = re.fullmatch(r"\d{8}-\d{6}-(.+)", path.name)
        if name and path.is_dir():
            saved = path / "result.json"
            result = json.loads(saved.read_text(encoding="utf-8")) if saved.is_file() else {}
            found.append({"run": path.name, "name": name[1], "ok": result.get("ok", False),
                          "kept": (path / "KEEP").is_file()})
    return found


def find_run(text):
    path = RUNS / Path(text).name
    if not re.fullmatch(r"\d{8}-\d{6}-.+", path.name) or not path.is_dir():
        raise Failure(f"no such run: {text}")
    return path


def clean(keep=KEEP_RUNS):
    """Delete old runs: of each kind, all but the newest good and the newest failed ones.
    Good runs of real games stay: they take long to repeat, and no other copy of their raw data exists."""
    removed, seen = [], {}
    unfinished = json.loads(GAMES_STATE.read_text(encoding="utf-8"))["run"] if GAMES_STATE.is_file() else None
    for run in stored_runs():
        if run["kept"] or run["run"] == unfinished or (run["name"] == "games" and run["ok"]):
            continue
        kind = run["name"], run["ok"]
        seen[kind] = seen.get(kind, 0) + 1
        if seen[kind] > keep:
            shutil.rmtree(RUNS / run["run"])
            removed.append(run["run"])
    # Backups of the Vita's own files. The one of an unfinished session is still needed.
    active = json.loads(SESSION.read_text(encoding="utf-8"))["backup"] if SESSION.is_file() else None
    backups = [p for p in sorted((LOCAL / "vita-backup").glob("*"), reverse=True)
               if p.is_dir() and re.match(r"\d{8}-\d{6}", p.name) and str(p) != active]
    for path in backups[KEEP_BACKUPS:]:
        shutil.rmtree(path)
        removed.append(path.name)
    return removed


def keep_command(args):
    path = find_run(args.run)
    (path / "KEEP").write_text("bench.py clean leaves this run alone; delete this file to release it\n")
    return {"kept": path.name}


def compare(args):
    """Judge every metric of a run against an earlier run of the same kind."""
    before, after = find_run(args.before), find_run(args.after)
    names = [p.name for p in sorted(before.glob("*.tsv")) if re.fullmatch(r"run\.tsv|\d+x\d+\.tsv", p.name)]
    if not names or any(not (after / name).is_file() for name in names):
        raise Failure("these runs hold no results that can be compared")
    regressions, percent, text = {}, args.percent, ""
    for name in names:
        platform = re.search(r"^meta\tplatform\t(\w+)", (after / name).read_text(encoding="utf-8"), re.M)[1]
        percent = TOLERANCE[platform] if args.percent is None else args.percent
        done = ge("gate", before / name, after / name, percent, check=False)
        if done.returncode and "metrics regressed by more than" not in done.stderr:
            raise Failure(done.stderr.strip())
        regressions[name] = [line.strip() for line in done.stderr.splitlines()[1:] if line.strip()]
        text += ge("report", before / name, after / name).stdout + "\n"
    saved = after / f"compare-{before.name}.md"
    saved.write_text(text, encoding="utf-8", newline="\n")
    result = {"before": before.name, "after": after.name, "percent": percent, "regressions": regressions,
              "report": short(saved)}
    if any(regressions.values()):
        raise Failure("the later run regressed", regressed=True, **result)
    return {"regressed": False, **result}


# --- other commands ---------------------------------------------------------------------------

def env_command(_args):
    prepare_vita()
    return vita_env()


def build(_args):
    clone = "target/audit-native"
    script = (f"set -e; sh device/build.sh; [ -d {clone} ] || {{ mkdir -p target; git clone -q "
              f"https://github.com/mrfiskare/adrenaline-native-res {clone}; "
              f"git -C {clone} checkout -q --detach {NATIVERES}; }}; python3 tools/verify-native.py {clone}")
    if linux(script).returncode:
        raise Failure("the build failed")
    return {"plugin": sha256(PLUGIN)}


def doctor(_args):
    """What is there, and which commands can therefore run. A Vita that is off is not an error."""
    def attempt(check):
        try:
            return {"ok": True, "detail": check()}
        except Failure as error:
            return {"ok": False, "detail": str(error)}

    def exists(hint, *paths):
        if not all(p.is_file() for p in paths):
            raise Failure(hint)
        return "ready"

    def toolchain():
        if not (shutil.which("cargo") or shutil.which("wsl.exe")):
            raise Failure("install Rust, or WSL with Rust")
        return "ready"
    checks = {
        "cli": attempt(toolchain),
        "helpers": attempt(lambda: exists("run bench.py build", PLUGIN, *(
            DEVICE / n for n in ("envprobe.vpk", "EBOOT.PBP", "gebench_boot.prx")))),
        "gxm_suite": attempt(lambda: exists("pass --rebuild or --vpk", GXM / "build/vita/gecheck.vpk")),
        "vita3k": attempt(lambda: f"official build {vita3k_pin()}, downloaded on first use"),
        "vita": attempt(lambda: vita("status")["command_detail"]),
    }
    good = {name: check["ok"] for name, check in checks.items()}
    on_vita = good["cli"] and good["helpers"] and good["vita"]
    return {"checks": checks, "interrupted_session": SESSION.is_file(), "can_run": {
        "gxm --on vita": on_vita and good["gxm_suite"],
        "gxm --on vita3k": good["cli"] and good["vita3k"] and good["gxm_suite"],
        "live": on_vita, "overhead": on_vita}}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, handler, text, measures=False):
        q = sub.add_parser(name, help=text, description=text)
        q.set_defaults(handler=handler, measures=measures)
        return q

    add("doctor", doctor, "what is available, and which commands can run")
    add("build", build, "build the device helpers and the NativeRes recorder", True)
    add("env", env_command, "firmware and clocks of the Vita", True)
    q = add("gxm", gxm, "measure the ge-gxm conformance suite", True)
    q.add_argument("--on", choices=("vita", "vita3k", "both"), default="both")
    q.add_argument("--runs", type=int, default=2, help="repetitions, merged into one run (default 2)")
    q.add_argument("--rebuild", action="store_true", help="build ge-gxm first")
    q.add_argument("--vpk", type=Path, help="default: GE_GXM/build/vita/gecheck.vpk")
    q.add_argument("--build", help="ge-gxm commit the VPK was built from, if it is not the current one")
    q.add_argument("--settle", type=int, default=110, help="seconds without traffic to the Vita per run")
    q = add("live", live, "record NativeRes on the Vita; installs, then removes, its plugins", True)
    q.add_argument("--scene", action="append", choices=list(SCENES), help="repeatable; default fps60")
    q.add_argument("--runs", type=int, default=1, help="recordings of each scene")
    q = add("overhead", overhead, "compare stock Adrenaline, NativeRes and the recorder", True)
    q.add_argument("--scene", choices=list(SCENES), default="heavy")
    q = add("gameplay", gameplay, "run one verified commercial-game playbook on the Vita", True)
    q.add_argument("playbook", help="bundled playbook name or JSON path")
    q.add_argument("--titleid", help="installed LiveArea bubble title ID (overrides local config)")
    q.add_argument("--check", action="store_true", help="read-only device and playbook preflight")
    q.add_argument("--idle", action="store_true", help="confirm the Vita is idle at an unlocked LiveArea")
    q.add_argument("--live-meta", type=Path, help="optional metadata for an already deployed GB1 recorder")
    mode = q.add_mutually_exclusive_group()
    mode.add_argument("--supervised", action="store_true", help="confirm checkpoints on the terminal")
    mode.add_argument("--calibrate", action="store_true", help="record private operator observations for calibration")
    q.add_argument("--attach", metavar="PHASE", help="observe an already running game; skip launch and quit")
    q.add_argument("--through", metavar="PHASE", help="stop after this checkpoint (e.g. launch/input test)")
    q.add_argument("--keep-open", action="store_true", help="leave the title open for operator exit")
    q.add_argument("--direct", action="store_true", help="launch through regular Adrenaline using the bubble only as metadata")
    q.add_argument("--psp-path", help="with --direct, use an explicitly allowlisted path instead of bubble metadata")
    q.add_argument("--cadence", action="store_true", help="measure held-input PSP output with installed stock sampler")
    q = add("cadence-setup", cadence_setup, "temporarily install or restore the stock PSP sampler", True)
    q.add_argument("--idle", action="store_true", help="confirm Adrenaline is closed at LiveArea")
    q.add_argument("--remove", action="store_true", help="restore the stock plugin list and remove sampler files")
    add("gameplay-list", lambda _: {"playbooks": list(game_books())}, "list bundled commercial playbooks")
    add("gameplay-all", gameplay_all, "run assisted functional trials for the configured games", True)
    q = add("gameplay-compare", gameplay_compare, "compare compatible commercial GB1 recorder windows")
    q.add_argument("before")
    q.add_argument("after")
    add("games-check", games_check, "what is still missing before real games can run unattended")
    for name, text in (("games", "measure real games in every setup, unattended"),
                       ("launch-test", "start real games repeatedly and count what goes wrong"),
                       ("games-learn", "show each screen of a game's route once, by answering files")):
        q = add(name, games_command, text, True)
        q.add_argument("--profile", action="append", help="a profile of local/games.json; repeatable")
        if name == "games-learn":
            q.add_argument("game", nargs=1)
            q.set_defaults(runs=1)
        else:
            q.add_argument("--game", action="append", help="a game of local/games.json; repeatable; default all")
            q.add_argument("--runs", type=int, default=3 if name == "games" else 5, help="trials of each game and setup")
    q = add("games-restore", games_restore, "take an unfinished session of real games off the Vita", True)
    q.add_argument("--savestates", action="store_true", help="also delete the save states kept for later sessions")
    q = add("compare", compare, "fail if the later run regressed")
    q.add_argument("before")
    q.add_argument("after")
    q.add_argument("--percent", type=float, help=f"allowed loss (default by platform: {TOLERANCE})")
    add("runs", lambda _: {"runs": stored_runs()}, "list the stored results, newest first")
    q = add("keep", keep_command, "protect a run, such as a baseline, from cleanup")
    q.add_argument("run")
    q = add("clean", lambda a: {"removed": clean(a.keep)}, "delete old results now", True)
    q.add_argument("--keep", type=int, default=KEEP_RUNS, help=f"newest runs to keep of each kind (default {KEEP_RUNS})")
    add("restore", restore, "undo an interrupted live session on the Vita", True)
    args = parser.parse_args()
    if getattr(args, "runs", 1) < 1 or (args.command == "clean" and args.keep < 0):
        parser.error("the number is too small")
    code, result = 0, {}
    try:
        if args.measures:
            with exclusive():
                try:
                    result = args.handler(args)
                finally:
                    if args.command in ("gxm", "live", "overhead"):
                        clean()
        else:
            result = args.handler(args)
    except Failure as error:
        code, result = error.code, {**error.details, "error": str(error)}
    except Exception as error:  # An agent must get its JSON object whatever happens.
        traceback.print_exc()
        code, result = 1, {"error": f"{type(error).__name__}: {error}"}
    print(json.dumps({"ok": code == 0, "exit_code": code, "command": args.command, **result}, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
