#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the production CLI against upstream replay, never implement a dump runner."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
native = Path(sys.argv[1]).resolve()
out = root / "target/replay-audit"
out.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()
env["RUST_MIN_STACK"] = "16777216"
env["CARGO_TARGET_DIR"] = str(root / "target/nativeres")
subprocess.run(["cargo", "build", "--release", "--locked", "--manifest-path", str(native / "Cargo.toml"), "-p", "nativeres-replay"], check=True, env=env)
subprocess.run(["cargo", "build", "--locked"], cwd=root, check=True)
cli = root / "target/debug/ge-bench"
replay = root / "target/nativeres/release/replay"
subprocess.run([str(cli), "fixture-suite", str(native), str(out / "dumps/synthetic")], cwd=root, check=True)
results = []
for dump in sorted((out / "dumps/synthetic").glob("*.bin")):
    sha = hashlib.sha256(dump.read_bytes()).hexdigest()
    meta = (root / "examples/host-meta.tsv").read_text()
    rows = [row for row in meta.splitlines() if not row.startswith(("meta\tscene\t", "meta\tbuild\t", "meta\thost\t"))]
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=native, capture_output=True, text=True, check=True).stdout.strip()
    rows.extend(["meta\tbuild\t" + revision, "meta\thost\tx86_64-linux-wsl2-uncontrolled"])
    rows.append("meta\tscene\t" + dump.stem + ":sha256:" + sha)
    (out / "meta.tsv").write_text("\n".join(rows) + "\n")
    for mode in ["walk", "stats", "produce", "full"]:
        outputs = []
        for variant in ["a", "b"]:
            path = out / f"{dump.stem}-{mode}-{variant}.tsv"
            subprocess.run([str(cli), "replay", str(out / "meta.tsv"), str(replay), str(dump), mode, "2", "5", "1000", str(path)], cwd=root, check=True)
            outputs.append(path)
        report = subprocess.run([str(cli), "report", *map(str, outputs)], check=True, capture_output=True, text=True).stdout
        (out / f"{dump.stem}-{mode}.md").write_text(report)
        summary = subprocess.run([str(cli), "summary", str(outputs[0])], check=True, capture_output=True, text=True).stdout
        (out / f"{dump.stem}-{mode}-summary.tsv").write_text(summary)
        results.append({"workload": dump.stem, "mode": mode, "sha256": sha, "status": "pass", "warmup_batches": 2, "samples": 5, "runs": 1000})
# Delegate the real regression runner. Baselines are repository-owned synthetic hashes.
for name in ["expected.txt", "expected-raw.txt"]:
    baseline = root / "tests/fixtures" / name
    if baseline.exists():
        (out / name).write_bytes(baseline.read_bytes())
env["NATIVERES_TESTS"] = str(out)
if (out / "expected.txt").exists():
    subprocess.run([str(cli), "regression", str(native)], cwd=root, env=env, check=True)
else:
    sys.exit("Synthetic baselines missing; replay passed but regression has NOT passed")
(out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
print(f"PASS {len(results)} workload/mode pairs, independent A/B runs and upstream CPU/raw regression")
