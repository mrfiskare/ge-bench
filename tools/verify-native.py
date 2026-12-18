#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply and build ONLY a disposable pinned NativeRes clone. Reuses upstream scripts."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

bench = Path(__file__).resolve().parents[1]
root = Path(sys.argv[1]).resolve()
if root.parent != bench / "target" or root.name != "audit-native":
    sys.exit("Expected disposable target/audit-native clone")


def run(args, **kw):
    return subprocess.run(args, cwd=root, check=True, **kw)


revision = run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
assert revision == "5c03e693327a610ec3e5d043643c4cb1ef32e53b"
patch = bench / "patches/nativeres-measure.patch"
patched = sorted({line[6:].strip() for name in ("nativeres-measure.patch", "vitasdk-linker-compat.patch")
                  for line in (bench / "patches" / name).read_text().splitlines() if line.startswith("--- a/")})
changed = run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout.splitlines()
unexpected = [line for line in changed if line[3:] not in patched + ["vita/src/bench_measure.rs"]]
assert not unexpected, unexpected
# Start from the pinned files, so that an edited patch takes effect.
run(["git", "checkout", "--", *patched])
run(["git", "apply", "--check", str(patch)])
run(["git", "apply", str(patch)])
shutil.copyfile(bench / "patches/bench_measure.rs", root / "vita/src/bench_measure.rs")
env = os.environ.copy()
env["VITASDK"] = env.get("VITASDK", "/usr/local/vitasdk")
env["PSPDEV"] = env.get("PSPDEV", "/usr/local/pspdev")
env["PATH"] = os.pathsep.join([str(Path.home() / ".cargo/bin"), env["VITASDK"] + "/bin", env["PSPDEV"] + "/bin", env["PATH"]])
env["NATIVERES_CARGO_HOME"] = str(Path.home() / ".cargo")
env.pop("CARGO_TARGET_DIR", None)
help_text = run([env["VITASDK"] + "/bin/arm-vita-eabi-ld", "--help"], capture_output=True, text=True).stdout
compat = "--section-ordering-file" not in help_text
if compat and "INSERT BEFORE" not in (root / "scripts/hot-order.py").read_text():
    run(["git", "apply", str(bench / "patches/vitasdk-linker-compat.patch")])
results = {"revision": revision, "legacy_linker_compat": compat, "builds": {}}
out = bench / "target/native-builds"
out.mkdir(exist_ok=True)
for mode in ["off", "on"]:
    env.pop("BENCH_MEASURE", None)
    if mode == "on":
        env["BENCH_MEASURE"] = "1"
    with (out / (mode + ".log")).open("w") as log:
        run(["sh", "scripts/build-plugin.sh"], env=env, stdout=log, stderr=subprocess.STDOUT)
    symbols = run([env["VITASDK"] + "/bin/arm-vita-eabi-nm", "-C", "target/plugin/nativeres.elf"], capture_output=True, text=True).stdout
    # Older VitaSDK binutils cannot demangle Rust v0 names; the module token survives.
    assert ("bench_measure" in symbols) == (mode == "on")
    undefined = run([env["VITASDK"] + "/bin/arm-vita-eabi-nm", "-u", "target/plugin/nativeres.elf"], capture_output=True, text=True).stdout
    assert not undefined.strip(), undefined
    artifacts = {}
    for source in ["target/nativeres.prx", "target/adrenaline-native-res.suprx", "target/plugin/nativeres.elf"]:
        p = root / source
        data = p.read_bytes()
        assert data
        artifacts[p.name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        shutil.copyfile(p, out / (mode + "-" + p.name))
    results["builds"][mode] = artifacts
    print(f"PASS {mode}: PSP PRX, Vita ELF/SELF; instrumentation symbols verified; no undefined symbols")
(out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
