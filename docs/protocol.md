# Repeatable measurement protocol

**Standalone acceptance is software-only. Physical measurements are deferred to
the final optimized NativeRes integration milestone.** No maintainer installation,
game launch, log collection, transfer or manual benchmark is requested during
ge-bench development. The later lab procedure below documents measurement boundaries;
it is not a prerequisite for using or completing this toolkit.

## Consolidated unattended software session

```sh
python3 tools/verify-software.py --native "$NATIVERES_ROOT"
# With installed SDKs and the disposable clone described in patches/README.md:
python3 tools/verify-software.py --native target/audit-native --targets
```

The session performs formatting, debug/release tests, lint, executable examples,
actual instrumentation export/import/report tests, six generated workloads in all
four replay modes, and upstream CPU/raw corpus regression. `--targets` additionally
cross-builds PSP/Vita with instrumentation off/on. `target/acceptance/results.json`
contains per-check status, exit code and elapsed host seconds; associated logs,
`target/replay-audit/results.json` and `target/native-builds/results.json` retain
workload identities and artifact hashes for automated consumers. An absent optional
input is not a passed corpus/target gate. Default `cargo test` needs none of them.

## Host replay baseline (usable without any sibling's unfinished work)

Set `NATIVERES_ROOT` to a clean NativeRes checkout at the recorded revision. All
paths below are shell variables or repository-relative; put artifacts in ignored
`target/` or `local/`. Build products must not modify read-only references.

```sh
cargo test --workspace --locked
export CARGO_TARGET_DIR="$PWD/target/nativeres"
export RUST_MIN_STACK=16777216
cargo test --manifest-path "$NATIVERES_ROOT/Cargo.toml" -p nativeres-core
cargo build --release --manifest-path "$NATIVERES_ROOT/Cargo.toml" -p nativeres-replay

# No game corpus needed: upstream's existing writer creates one synthetic rectangle.
cargo run -- fixture "$NATIVERES_ROOT" target/rectangle.bin
# Full workload verification, generated authorized data and committed synthetic baselines:
python3 tools/verify-replay.py "$NATIVERES_ROOT"
```

Prepare `local/metadata.tsv` from `examples/host-meta.tsv`. Set build to the
**NativeRes** SHA, correct host class and source settings, and scene to an input
identifier/content SHA. The rectangle stays `synthetic=true`; an authorized game
dump uses `synthetic=false`. For each measured variant build the same release mode
with the same compiler, instrument feature and flags. Do not compare debug to
release or different quality modes.

```sh
cargo run -- replay local/metadata.tsv target/nativeres/release/replay \
  target/rectangle.bin full 2 10 10000 local/run-a.tsv
cargo run -- replay local/metadata.tsv target/nativeres/release/replay \
  target/rectangle.bin full 2 10 10000 local/run-b.tsv
cargo run -- report local/run-a.tsv local/run-b.tsv
cargo run -- summary local/run-a.tsv
```

This launches 2 discarded batches and 10 sampled batches, 10,000 upstream iterations
each. Each batch starts a fresh process; caches warm **within** a batch, not across
processes. This intentionally measures upstream's actual batch benchmark, not
per-frame presentation. Actual wall windows include process startup; recorded
durations come from replay's internal Instant region. Repeat for `walk`, `stats`,
`produce`, `full`; do not add or subtract them as exact stage partitions. Identify
large mode differences as leads, then profile the corresponding device lane.

Keep the machine idle, use a stable power/governor policy, disclose uncontrolled
clocks/WSL/virtualization. Retain batch spread/max and repeat runs; a tiny synthetic
rectangle is a tooling smoke measurement, not game evidence or a stock baseline.
Do not treat small differences between identical builds as optimizations.

Optional authorized NativeRes corpus:

```sh
export NATIVERES_TESTS=/path/to/authorized-tests
cargo run -- regression "$NATIVERES_ROOT"
```

This delegates `cargo test --release --locked -p nativeres-replay --test regression --
--nocapture`, retaining expected CPU and raw hashes/diff baselines. Missing variable
prints SKIP. Invalid configured layout fails. Upstream may pass with no dumps: its
explicit "nothing to replay" is **not corpus validation**. Do not set
`NATIVERES_UPDATE_EXPECTED` during validation. No second corpus runner is included.
PPSSPP framedumps must use PPSSPP's existing playback; they cannot be given to
NativeRes replay. No physical-Vita claim follows from either host renderer.

## Deferred integration-lab session: finite live recording

See [patch instructions](../patches/README.md). It adds only instrumentation,
behind `bench-measure`, with no render/GE scheduling or optimization changes.

1. Record build SHA **and patch identity**, firmware, CPU/GPU/bus fixed clocks,
   960×544 output, complete settings, game/scene ID and deterministic scene procedure.
2. Restart Adrenaline for each recording. The first observed game flip starts
   a 30-second warmup followed by a 30-second sample. Reach the agreed scene before
   the warmup ends. Use a repeatable static scene or repeatable input sequence;
   avoid menus/loading during the sample unless those are the scene under test.
3. Keep the scene running past 61 seconds. The existing low-priority writer saves
   `ux0:data/nativeres/bench.tsv` **after** the sample ends. No storage writes are
   introduced during the sample. Three SPSC rings reserve 1 MiB (1,048,576 bytes) total;
   disclose this memory/instrumentation cost. No new threads, sockets or profiler UI.
4. Copy the file to `local/` after capture, check the renderer/user log's bench
   status, and import with a completed device metadata template:

   ```sh
   cargo run -- import live local/device-meta.tsv local/bench.tsv local/device.tsv
   cargo run -- validate local/device.tsv
   cargo run -- report local/device.tsv
   ```

5. Inspect import errors, loss/clock status, sample counts, distinct native counts,
   repeat/fallback counts, game/native interval FPS and p50/p95/p99/1% low.
   Game events are observed PSP flips, not an instruction-level game-progress proof.
   Missing/duplicate IDs, non-monotonic times, incomplete export, FIFO mismatches,
   queue failure or overflow invalidate the session. Restart after savestates,
   pauses, game changes or a wrap/reset ambiguity.
6. Presentation boundary is successful `sceDisplaySetFrameBuf` callback return,
   paired to the queued buffer/ID. It is after GPU completion but may request
   next-vblank scanout. **It is not a measured physical display timestamp.**
   Queue-to-setbuf duration uses one ARM clock; game→display latency is unavailable
   without clock calibration. Validate FIFO correspondence on hardware first.
7. Record explicit dropped-frame counters where available, and distinguish them
   from repeats, fallbacks and capture-event loss. Do not infer dropped frame counts
   by adding counters with overlapping definitions. Fallback rates use observed
   display-event counts as denominator; a fallback never counts as native success.

### Instrumentation overhead calibration

Use an ABBA sequence of identical on/off builds and scenes, at the same fixed
clocks, thermal/power conditions and duration. Off = build without `bench-measure`.
On = feature enabled; no cycles or synchronous GPU-drain timing. Use the same
independent observer for both (e.g. external high-frame-rate capture, or identical
existing diagnostic-label sampling on both); an off build cannot supply events
from an absent instrument. Measure game/native cadence and lows in both, record
absolute and percentage changes, memory cost and observer limitations. Do not
subtract an assumed overhead. The ordinary comparison command intentionally rejects
different instrumentation metadata. No calibrated overhead value is available yet.

If detailed capture/recorder profiling is necessary, enable one thread's cycle
parts at a time, pin its core, collect CALIBRATION entries, retain raw and adjusted
counts and DROPPED readings, and repeat the on/off calibration. Phase sampling
likewise requires an actual extension sampler and disclosed interval. Treat
`sceGxmFinish` mode 2 as a serialized diagnostic experiment, not normal-throughput
evidence. Host instruction counts do not predict Vita costs.

## Deferred hardware evidence gate

Run the session as one automated integration-lab job, not individual category tests.
The final integration environment owns device deployment/startup and extraction;
ge-bench introduces no device-control daemon. Install the built SUPRX using the
pinned NativeRes README's existing Adrenaline activation path (the PRX is embedded),
use the same fixed-clock scene in all trials, and retain SHA/patch/settings metadata.
The recorder automatically warms up for 30 seconds, measures for 30 seconds and
exports after 61 seconds. One export includes every enabled category. A failed
import is a failed session, not a request to manually assess each metric.

### Optional transport: ge-vita-companion

[ge-vita-companion](https://github.com/mrfiskare/ge-vita-companion) can fetch the
file from a Vita on your network. Any other way of copying it works equally well.
No build, host test or CI job needs it or a Vita.

```sh
export GE_VITA_COMPANION="${GE_VITA_COMPANION:-../ge-vita-companion}"
python "$GE_VITA_COMPANION/tools/vitactl.py" status      # exit 4: report as not run
python "$GE_VITA_COMPANION/tools/vitactl.py" download ux0:data/nativeres/bench.tsv local/bench.tsv
```

If the checkout is missing or `status` exits with 4, report the hardware check as
**not run**, with the reason. That is neither a pass nor a fail.

- Poll and transfer nothing during the 30-second warmup and the 30-second sample:
  FTP uses the Vita's CPU, storage and Wi-Fi. Download only after the export.
- VitaCompanion itself stays loaded during the run. Say so in the notes you keep
  with the report; the schema has no field for it.
- `vitactl` does not install taiHEN plugins, edit the taiHEN config, set clocks or
  launch Adrenaline. The console's owner does that and starts the scene.

The ge-gxm conformance suite needs no plugin, so it can run unattended. With
`GEGPU0001` in `allowed_titleids`, its log and stop file in `write_roots`, and a
`gecheck.vpk` built as the ge-gxm README describes:

```sh
python "$GE_VITA_COMPANION/tools/vitactl.py" run-app --vpk ../ge-gxm/build/vita/gecheck.vpk \
  --log ux0:data/gegpu0001.log --until "^SUITE cases=" --settle 120 --timeout 400 \
  --stop-file ux0:data/gegpu0001.stop --stopped "^DONE " --out local/gegpu0001.log
```

`--settle` keeps the network quiet while the suite runs; raise it if the suite takes
longer. Import the log with the [ge-gxm adapter](adapters.md), using `boundary=render-readback`
and the firmware and clocks the console really used. If those are unknown, do not
import it as a Vita run. The values are render, synchronization and readback times,
never game or GPU performance.

### Analysis

Once `bench.tsv` is on the PC, these commands are the entire analysis job;
nonzero exit means fail:

```sh
ge-bench import live device-meta.tsv bench.tsv device.tsv
ge-bench validate device.tsv
ge-bench summary device.tsv > summary.tsv
ge-bench report device.tsv > report.md
```

Pass criteria: complete end marker, no overflow/clock/queue/buffer-pairing errors,
valid identities/order, and matching run metadata. A missing metric is unavailable,
not zero or a failed device. Acceptance does not require the scene to trigger every
fallback/resource behavior. Deterministic host tests already cover exceptional paths.
ABBA with the same independent observer, and any physical scanout/latency checks,
remain full-system evidence gates at final integration; no device result is claimed now.

Future lab evidence to retain in the consolidated session:

- [x] Patch-off and patch-on cross-build using installed SDKs, upstream scripts and
      pinned nightly; feature-off symbols absent, feature-on present, ELF linkage checked.
- [ ] Verify file export, buffer identity pairing, actual clock/firmware metadata,
      expected event counts and zero loss/errors on physical Vita.
- [ ] Validate native/fallback transitions, repeats and 20/30/60-FPS scenes.
- [ ] Match successful setbuf callbacks to externally observed display changes;
      report physical latency separately, or leave unavailable.
- [ ] Run ABBA overhead calibration, repeated scene trials and worst-case scenes.
- [ ] Collect a genuine stock Adrenaline baseline using equivalent observation,
      quality, fixed clocks and conditions. No stock baseline is bundled.
- [ ] Compare game FPS, distinct native cadence, lows, tails, fallbacks/drops and
      latency where measurable. Diagnose whether game/capture/copy/CPU submission/
      GPU waits/presentation dominate, without summing concurrent work.
- [ ] Check proposed system goals (95% average/cadence, 90% low, ≤one game frame
      added latency) only with matched full-system evidence. These remain targets.

Vita3K was investigated: official build 4691 (`8041ef142`), the one this ecosystem
uses, leaves sceCompatStart,
sceCompatReadShared32 and sceCompatLCDCSync unimplemented. This NativeRes plugin
depends on Adrenaline/ScePspemu, so it has no supported standalone Vita3K execution
path. No emulator/device performance is claimed; host platform-call tests and real
target builds provide the applicable software verification.
