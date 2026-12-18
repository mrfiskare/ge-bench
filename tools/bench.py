#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One command for device and emulator measurements. Python standard library only.

  bench.py doctor                          what is available on this computer and console
  bench.py build                           build the device helpers and the NativeRes recorder
  bench.py env                             firmware and clocks of the Vita
  bench.py gxm --on vita|vita3k|both       measure the ge-gxm conformance suite
  bench.py live [--scene NAME ...]         record NativeRes presenting generated PSP scenes
  bench.py overhead                        stock Adrenaline, NativeRes and the recorder compared
  bench.py restore                         undo an interrupted live session on the Vita

The Vita is reached through ge-vita-companion (GE_VITA_COMPANION, default ../ge-vita-companion),
the emulator is the official build pinned in ge-gxm (GE_GXM, default ../ge-gxm). Exit code 4 means "not run": the target is not available.
Results go to local/runs/<time>-<name>/.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "local"
DEVICE = ROOT / "target/device"
PLUGIN = ROOT / "target/native-builds/on-adrenaline-native-res.suprx"
NATIVERES = "5c03e693327a610ec3e5d043643c4cb1ef32e53b"
COMPANION = Path(os.environ.get("GE_VITA_COMPANION") or ROOT.parent / "ge-vita-companion").resolve()
GXM = Path(os.environ.get("GE_GXM") or ROOT.parent / "ge-gxm").resolve()
SESSION = LOCAL / "live-session.json"
NOT_RUN = 4

WORK = "ux0:data/agent-test"
TAI = "ur0:tai/config.txt"
SUPRX = "ur0:tai/gebench-nativeres.suprx"
PLUGINS = "ux0:pspemu/seplugins"
GAME = "ux0:pspemu/PSP/GAME/GEBENCH"
RECORDING = "ux0:data/nativeres/bench.tsv"
TAI_BLOCK = f"\n# ge-bench live session; tools/bench.py restore removes it\n*PSPEMUCFW\n{SUPRX}\n"
SCENES = {"fps60": 60, "fps30": 30, "fps20": 20, "mixed": None, "fallback": None, "heavy": None}


class Failure(Exception):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def say(text):
    print(text, flush=True)


# --- programs on this computer ----------------------------------------------------------------

def linux(script):
    """Run a shell script where the Unix toolchains are: here, or in WSL on Windows."""
    if os.name == "nt":
        if not shutil.which("wsl.exe"):
            raise Failure("building on Windows needs WSL", NOT_RUN)
        return subprocess.run(["wsl.exe", "--exec", "bash", "-lc", script], cwd=ROOT)
    return subprocess.run(["bash", "-lc", script], cwd=ROOT)


_ge_bench = None


def ge(*args, check=True):
    """Run the ge-bench CLI. Paths are passed relative to the repository, so they also work in WSL."""
    global _ge_bench
    if _ge_bench is None:
        native = shutil.which("cargo") is not None
        build = "cargo build --quiet --release --locked"
        done = subprocess.run(build.split(), cwd=ROOT) if native else linux(build)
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
    path = LOCAL / "runs" / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    path.mkdir(parents=True)
    return path


def write_meta(path, **meta):
    path.write_text("ge-bench\t1\n" + "".join(f"meta\t{k}\t{v}\n" for k, v in meta.items()),
                    encoding="utf-8", newline="\n")


def report(run, directory):
    (directory / "report.md").write_text(ge("report", run).stdout, encoding="utf-8", newline="\n")
    (directory / "summary.tsv").write_text(ge("summary", run).stdout, encoding="utf-8", newline="\n")


# --- the Vita ---------------------------------------------------------------------------------

def vita(*args, check=True, live=False):
    """Run one vitactl command. Only live sessions may write outside its configured directories."""
    tool = COMPANION / "tools/vitactl.py"
    if not tool.is_file():
        raise Failure("ge-vita-companion is not there; set GE_VITA_COMPANION", NOT_RUN)
    env = os.environ.copy()
    if live:
        env["VITACTL_CONFIG"] = str(live_config())
    done = subprocess.run([sys.executable, str(tool), *map(str, args)], cwd=ROOT, env=env,
                          capture_output=True, text=True, encoding="utf-8")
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
    vita("status")
    log = LOCAL / "env.log"
    if reload:
        flag = LOCAL / "reload"
        flag.write_text("1\n")
        vita("mkdir", WORK)
        vita("upload", flag, f"{WORK}/ge-bench-env.reload")
    vita("run-app", "--vpk", vpk, "--log", f"{WORK}/ge-bench-env.log", "--until", "^DONE",
         "--timeout", 60, "--interval", 1, "--out", log)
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
    done: the Vita halts an app that stays idle, and it would then never see a later stop file."""
    log, stop = "ux0:data/gegpu0001.log", "ux0:data/gegpu0001.stop"
    flag = LOCAL / "stop"
    flag.write_text("stop\n")
    vita("delete", log)
    vita("install", vpk)
    try:
        vita("upload", flag, stop)
        vita("launch", "GEGPU0001")
        # Quiet while the suite runs: polling would use the Vita's CPU, storage and Wi-Fi.
        time.sleep(settle)
        wait_for(log, out, r"^DONE ", 300, "the end of the suite")
    finally:
        vita("quit", "GEGPU0001", check=False)
        vita("delete", stop, check=False)
        vita("uninstall", "GEGPU0001")


def gxm(args):
    vpk = (args.vpk or GXM / "build/vita/gecheck.vpk").resolve()
    if not vpk.is_file():
        raise Failure("no gecheck.vpk: build ge-gxm or pass --vpk", NOT_RUN)
    build = args.build or subprocess.run(["git", "rev-parse", "HEAD"], cwd=GXM, capture_output=True,
                                         text=True).stdout.strip()
    platforms = ["vita", "vita3k"] if args.on == "both" else [args.on]
    if "vita3k" in platforms:
        vita3k_exe()
    if "vita" in platforms:
        vita("status")
    results = {}
    for platform in platforms:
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
            results[platform, resolution] = merged
        report(directory / "960x544.tsv", directory)
        say(f"{platform}: PASS, {args.runs} run(s); {directory.relative_to(ROOT).as_posix()}")
    if len(platforms) == 2:
        for resolution in ("480x272", "960x544"):
            say(f"{resolution}: " + ge("parity", results["vita", resolution], results["vita3k", resolution]).stdout.strip())


# --- live NativeRes recordings ----------------------------------------------------------------

def restore(_args=None):
    """Undo everything the journal lists. Safe to repeat."""
    if not SESSION.is_file():
        say("Nothing to restore")
        return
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


def install_live(env_source):
    """Put the recorder, the scene and the one-shot autoboot plugin on the Vita."""
    if SESSION.is_file():
        raise Failure("an earlier session was not restored: run bench.py restore")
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
    vita("status")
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
    say("\n".join(lines[4:]) + f"\n{directory.relative_to(ROOT).as_posix()}")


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
    say(f"{scene}: game {float(values['game.interval_fps']):.2f} fps, "
        f"native {float(values.get('native.interval_fps', 0)):.2f} fps, "
        f"repeats {values.get('repeat.total', '0')}, fallbacks {values.get('fallback.total', '0')}; "
        f"{directory.relative_to(ROOT).as_posix()}")
    expected = SCENES[scene]
    if expected and abs(float(values["game.interval_fps"]) - expected) > 0.02 * expected:
        raise Failure(f"{scene} should run at {expected} fps")


def need_built(*paths):
    for path in (PLUGIN, DEVICE / "EBOOT.PBP", DEVICE / "gebench_boot.prx", DEVICE / "envprobe.vpk", *paths):
        if not path.is_file():
            raise Failure("not built: run bench.py build")


def live(args):
    need_built()
    vita("status")
    try:
        env = install_live(vita_env)
        for scene in args.scene or ["fps60"]:
            for _ in range(args.runs):
                record(scene, new_run(f"live-{scene}"), env)
    finally:
        restore()


# --- other commands ---------------------------------------------------------------------------

def env_command(_args):
    for key, value in vita_env().items():
        say(f"{key}: {value}")


def build(_args):
    clone = "target/audit-native"
    script = (f"set -e; sh device/build.sh; [ -d {clone} ] || {{ mkdir -p target; git clone -q "
              f"https://github.com/mrfiskare/adrenaline-native-res {clone}; "
              f"git -C {clone} checkout -q --detach {NATIVERES}; }}; python3 tools/verify-native.py {clone}")
    if linux(script).returncode:
        raise Failure("the build failed")


def doctor(_args):
    def line(name, good, detail):
        say(f"{'ok     ' if good else 'missing'} {name}: {detail}")
    line("ge-bench CLI", shutil.which("cargo") or shutil.which("wsl.exe"), "cargo, or cargo in WSL")
    helpers = all((DEVICE / n).is_file() for n in ("envprobe.vpk", "EBOOT.PBP", "gebench_boot.prx"))
    line("device helpers", helpers and PLUGIN.is_file(), "bench.py build")
    line("ge-gxm suite", (GXM / "build/vita/gecheck.vpk").is_file(), "gecheck.vpk, for bench.py gxm")
    try:
        detail, good = f"official build {vita3k_pin()}, downloaded on first use", True
    except Failure as error:
        detail, good = str(error), False
    line("Vita3K", good, detail)
    try:
        detail, good = vita("status")["command_detail"], True
    except Failure as error:
        detail, good = str(error), False
    line("Vita", good, detail)
    if SESSION.is_file():
        line("last live session", False, "not restored: run bench.py restore")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, handler in (("doctor", doctor), ("build", build), ("env", env_command), ("restore", restore)):
        sub.add_parser(name).set_defaults(handler=handler)
    q = sub.add_parser("gxm", help="measure the ge-gxm conformance suite")
    q.add_argument("--on", choices=("vita", "vita3k", "both"), default="vita")
    q.add_argument("--runs", type=int, default=1, help="repetitions, merged into one run")
    q.add_argument("--vpk", type=Path, help="default: GE_GXM/build/vita/gecheck.vpk")
    q.add_argument("--build", help="ge-gxm commit the VPK was built from (default: HEAD of GE_GXM)")
    q.add_argument("--settle", type=int, default=110, help="seconds without traffic to the Vita per run")
    q.set_defaults(handler=gxm)
    q = sub.add_parser("overhead", help="compare stock Adrenaline, NativeRes and the recorder")
    q.add_argument("--scene", choices=list(SCENES), default="heavy")
    q.set_defaults(handler=overhead)
    q = sub.add_parser("live", help="record NativeRes on the Vita; installs, then removes, its plugins")
    q.add_argument("--scene", action="append", choices=list(SCENES), help="repeatable; default fps60")
    q.add_argument("--runs", type=int, default=1, help="recordings of each scene")
    q.set_defaults(handler=live)
    args = parser.parse_args()
    if getattr(args, "runs", 1) < 1:
        parser.error("--runs must be at least 1")
    try:
        args.handler(args)
    except Failure as error:
        print(("not run: " if error.code == NOT_RUN else "bench.py: ") + str(error), file=sys.stderr)
        return error.code
    return 0


if __name__ == "__main__":
    sys.exit(main())
