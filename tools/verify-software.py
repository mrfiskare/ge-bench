#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""One unattended host acceptance session, with local logs and machine-readable results."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--native", type=Path, help="pinned disposable NativeRes checkout for replay/recorder tests")
parser.add_argument("--targets", action="store_true", help="also build PSP/Vita on/off; requires target/audit-native and SDKs")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
out = root / "target/acceptance"
out.mkdir(parents=True, exist_ok=True)
checks = [
    ("format", ["cargo", "fmt", "--all", "--", "--check"]),
    ("optional-format", ["rustfmt", "--edition", "2021", "--check", "patches/bench_measure.rs", "tools/native_fixture.rs"]),
    ("harness-format", ["rustfmt", "--edition", "2021", "--config", "skip_children=true", "--check", "tools/patch_harness.rs"]),
    ("debug", ["cargo", "test", "--workspace", "--locked"]),
    ("release", ["cargo", "test", "--release", "--workspace", "--locked"]),
    ("lint", ["cargo", "clippy", "--workspace", "--all-targets", "--locked", "--", "-D", "warnings"]),
    ("device-runner", [sys.executable, "-B", "tools/test_bench.py"]),
    ("games-runner", [sys.executable, "-B", "tools/test_games.py"]),
    ("example-report", ["cargo", "run", "--locked", "--", "report", "examples/synthetic.tsv"]),
    ("example-compare", ["cargo", "run", "--locked", "--", "report", "examples/synthetic.tsv", "examples/synthetic.tsv"]),
    ("example-summary", ["cargo", "run", "--locked", "--", "summary", "examples/synthetic.tsv"]),
]
if args.native:
    native = str(args.native.resolve())
    checks.extend([
        ("instrumentation", ["cargo", "run", "--locked", "--", "patch-test", native, "all"]),
        ("replay", [sys.executable, "tools/verify-replay.py", native]),
    ])
if args.targets:
    checks.append(("targets", [sys.executable, "tools/verify-native.py", "target/audit-native"]))
results = {"format": "ge-bench-acceptance-1", "hardware": "deferred", "checks": []}
for name, command in checks:
    start = time.monotonic()
    with (out / (name + ".log")).open("w") as log:
        result = subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT)
    results["checks"].append({"name": name, "status": "pass" if result.returncode == 0 else "fail", "exit_code": result.returncode, "seconds": round(time.monotonic() - start, 3)})
    (out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(name + ": " + results["checks"][-1]["status"], flush=True)
sys.exit(any(c["status"] == "fail" for c in results["checks"]))
