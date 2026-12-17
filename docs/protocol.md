# Repeatable measurement protocol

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

## Optional finite live recording patch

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
   introduced during the sample. Two existing SPSC rings reserve 512 KiB (524,288 bytes) total;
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

## Hardware exit checklist

- [ ] Patch-off and patch-on cross-build using NativeRes's documented SDK image,
      target scripts and pinned nightly; inspect feature-off elimination.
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

Vita3K is an optional functional smoke path for plugin loading/export where
supported. It is neither a physical-Vita performance measurement nor a substitute
for SDK cross-build or the hardware checklist. No emulator run is claimed here.
