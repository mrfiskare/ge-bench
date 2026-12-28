# Repeatable measurement protocol

The software checks need no device. Device measurements run unattended with `tools/bench.py`.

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

## Device sessions

`tools/bench.py` does all of this unattended, with Python's standard library only. It needs a Vita set up for
[ge-vita-companion](https://github.com/mrfiskare/ge-vita-companion), except for `gxm --on vita3k`. On Windows the
builds run in WSL. Exit code 4 means that the target was not available: report that as **not run**, neither a
pass nor a fail.

| Command | What it measures |
|---|---|
| `env` | Firmware, and the clocks an ordinary application gets |
| `gxm --on vita\|vita3k\|both` | Render, synchronization and readback time of each ge-gxm conformance case |
| `live --scene NAME` | What NativeRes presents, with the recorder patch |
| `gameplay PLAYBOOK --titleid TITLE --check` | Read-only readiness for a commercial playbook |
| `compare BEFORE AFTER` | Nothing: it judges two stored runs of one kind, by default allowing 5% on the Vita and 30% in Vita3K |
| `overhead --scene NAME` | Game rate and draw time, timed by the scene itself, with stock Adrenaline, NativeRes without and NativeRes with the recorder, in the order ABCCBA |

Scenes are generated by `device/scene`, so they hold no game content: `fps60`, `fps30`, `fps20`, `mixed` (those
rates in turns of 5 seconds), `fallback` (the CPU draws every other 5 seconds) and `heavy` (64 draws per frame,
too slow for 60 fps). They are evidence about the pipeline, not about games.

Until the change to `PSP_DISPLAY_SETBUF_IMMEDIATE` the scenes drew into the buffer still on the screen, so Sony's
picture (stock Adrenaline, and NativeRes whenever it falls back) lacked the cubes not drawn yet. Natively drawn
frames come from the display list and not from that buffer. Rate and draw time are the same on the Vita (`fps60`
and `heavy`) and in the [host model](../tests/scanout/scanout.c), but the EBOOT's hash differs, so remeasure the
baseline before comparing.

**Vita and Vita3K.** Use both to check correctness, and only the Vita for speed. `parity` compares the cases that
completed, never the times: [they do not agree](verification.md#ge-gxm-suite-on-the-vita-and-in-vita3k).
Only the official Vita3K build pinned in ge-gxm is used.

**What a live session changes on the Vita.** It refuses to start if NativeRes or its files are already there.
Otherwise it backs up `ur0:tai/config.txt`, appends a block that loads the recorder for Adrenaline only, adds a
PSP plugin that starts the scene from the XMB, and has taiHEN read its config again, without a reboot. Afterwards
it removes its own lines and files, and restores `plugins.txt`. Every change is first written to
`local/live-session.json`, so `bench.py restore` can undo a session that was cut off. For these files and for
Adrenaline it passes `vitactl` a config of its own, in `local/`; yours is not changed.

**Conditions.** HENkaku can report a spoofed firmware to applications, so the version is read from a system
module. The recorder notes the real clocks, and an import with other clocks fails. NativeRes sets the CPU to
444 MHz by default. There is no traffic to the Vita while anything is measured, but VitaCompanion stays loaded.
The clocks of an ordinary application are read with the GPU at work, because an idle GPU reports a far lower one.

**Screen lock.** The Vita locks itself after some minutes without input (three on the console used here), and
suspends whatever runs behind the lock page about 10 seconds later. VitaCompanion's `nosleep` does not prevent
that. `vitactl` therefore unlocks the screen before each launch, and the recorder, the scene and the ge-gxm suite
reset the timer while they run.

**Cleanup.** A measurement first undoes a session that was cut off, and replaces test apps left behind. Afterwards
the newest 10 good and 10 failed runs of each kind stay in `local/runs/`, and 5 backups of the Vita's own files.
Good runs of real games all stay; delete their folders by hand.
`bench.py keep RUN` protects a baseline.

## Real games without supervision

`games`, `launch-test` and `games-learn` run the playbooks below without a person, measure stock and NativeRes in
the same way and recover from most crashes. See [real-games.md](real-games.md). They work with stock Adrenaline on a
Vita. The supervised commands below remain until NativeRes has been measured this way too.

## Commercial gameplay playbooks

The two [playbooks](../playbooks) are calibration templates. First verify the installed bubble's metadata
and launch permission (`vitactl.py app-info TITLE`). The owner can add each verified ID to the local
VitaCompanion allowlist and map the bundled playbook names to those IDs in `local/gameplay-config.json`
(a JSON object of playbook name → bubble ID). An explicit `--titleid TITLE` overrides that mapping.
With the intended renderer already deployed and identified, and the Vita idle at the unlocked LiveArea:

```sh
python tools/bench.py gameplay-list
python tools/bench.py gameplay chains-of-olympus --check
python tools/bench.py gameplay chains-of-olympus --idle --supervised --through load-game-selected
python tools/bench.py gameplay chains-of-olympus --idle --calibrate
python tools/bench.py gameplay chains-of-olympus --idle --supervised
python tools/bench.py gameplay-all
```

For supervised prompts enter `pass OBSERVATION` or `fail REASON`. Note the identifying on-screen features,
the actual response to input, and anything unexpected. Observations go into private per-trial checkpoint
files and the timeline. Calibration notes are for refining the route, not authorizing future inputs.
If the dedicated bubble fails but the game can start manually in Adrenaline, use e.g.
`gameplay chains-of-olympus --attach gameplay-started --supervised`. This trusts the operator to identify the
running game, starts at the named checkpoint, leaves the game open for manual exit, and does not collect GB1.
`gameplay-all` runs supervised functional trials and asks for an idle Vita before each game.

The runner does not switch plugins, check the foreground app, capture the screen or modify saves. It will
refuse to start if a synthetic session journal exists. Before reusing `restore` on an interrupted session,
compare the PSP plugin configuration against the journal's snapshot: `restore` replaces the PSP plugin
list and is not appropriate if that file has been independently edited since the snapshot.

Without terminal supervision, `local/gameplay/trial-*/checkpoint.json` announces the current checkpoint and its deadline. A calibrated
observer (human or trusted local phase detector) must observe the requested phase and atomically write
`<checkpoint-name>.json` in that trial directory, for example `{"result":"pass","evidence":"Load Game highlighted"}`.
Reply `fail` when a phase is wrong, not just late. A missing reply waits until the bounded deadline, then
aborts before the next input. Observe only in response to a checkpoint request; keep screenshots and transfers
outside action windows. For calibration, verify the agreed save or race and the sequence's visible response
through Adrenaline before using the playbook unattended. Do not select or restore a save unless the owner
has approved that state. If in-game actions could trigger autosaving during the route, stop the trial.

`timeline.jsonl` records actual host monotonic timestamps. `not_before_ms` sets a nominal earliest observation
time, never permission to send an input without evidence. `after_action_ms` also allows a minimum delay
relative to the preceding action, even after a late checkpoint. A timed input is one Vita-side press/wait/release
chain; a lost acknowledgement stops the trial rather than replaying the input. A window containing an input
is bracketed by host request and acknowledgement, not measured device input edges. Loading bounds include
checkpoint/observer latency. Release and targeted quit are attempted at completion or ordinary interruption;
inspect the Vita after ambiguous cleanup. Game progression can differ across renderers.

Optional `--live-meta local/device-meta.tsv` retains a fresh completed GB1 export and uses the existing live
importer. Its output describes the **recorder's** warmup/sample window, which has no clock synchronization
with the playbook. It cannot provide phase FPS or stock PSP cadence. Setbuf source counts distinguish distinct
native pictures, repeats and Sony fallbacks when GB1 is available. The final 960×544 display buffer can contain
an upscaled PSP picture; native source dimensions and visual correctness still need separate evidence.
`gameplay-compare BEFORE AFTER` accepts full, compatible trials with validated GB1 captures from
`local/gameplay/` and produces the Rust recorder-window comparison. It cannot compare primary gameplay
FPS or promote a renderer. Stock cadence currently requires independent capture or instrumentation.
Keep raw trial directories, screenshots and save details private. A checkpoint pass is not renderer acceptance.

See the [physical-Vita commercial pilot report](commercial-game-benchmarks.md) for what has been verified.

### Stock PSP sampled picture cadence

The synthetic stock workload counts its own render loop and logs `OBSERVED`; commercial software supplies
neither this marker nor its frame counts. GB1 observes NativeRes's PSP flip events through the NativeRes Vita
plugin and has a fixed first-flip-driven window. This stock sampler uses neither instrumentation path.

Build with `sh device/build.sh` in the SDK environment. With Adrenaline closed and the stock profile active,
run `python tools/bench.py cadence-setup --idle`. The sampler adds one PSP game plugin entry to the existing
`plugins.txt`; it does not edit taiHEN, Adrenaline binaries, saves, or game files.

```sh
python tools/bench.py gameplay chains-of-olympus --attach gameplay-started --supervised --cadence
python tools/bench.py gameplay underground-rivals --attach race-started --supervised --cadence
python tools/bench.py cadence-setup --idle --remove
```

Enter each confirmed gameplay phase before attaching. The host arms the sampler before the primary ten-second
hold and waits for a nonce-matched ready marker. The PSP sees the leading and trailing input edges at vblank;
its monotonic clock bounds the interval. Each vblank compares a fixed 240-pixel grid of the active PSP buffer
against the preceding grid, excluding padding, alpha and framebuffer address. It exports timestamps and
change flags only, after release. Host validation checks the matching token, input mode, duration, record count,
vblank continuity and completion. Cadence counts observed grid changes; no simulation FPS, framebuffer
submission rate, Vita scanout, native rendering or fallback metrics are inferred. Sparse reads and sampling
quantization can miss changes. Report the sampler's measured work separately from any paired overhead test.

Adrenaline is left open for normal PSP quit-to-XMB and closing its Vita card. Close it before removing the
sampler. `--remove` verifies that the PSP plugin list still matches the expected version before restoring it.
`--direct` opts into the experimental VitaCompanion regular-Adrenaline launch path. Use either previously
verified bubble metadata or `--psp-path` with an explicitly allowlisted path. A PSP boot acknowledgement is not
a visual checkpoint; direct launch did not reach gameplay for either commercial title in the M3.2 tests.

## Recording by hand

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
   without clock calibration.
7. Record explicit dropped-frame counters where available, and distinguish them
   from repeats, fallbacks and capture-event loss. Do not infer dropped frame counts
   by adding counters with overlapping definitions. Fallback rates use observed
   display-event counts as denominator; a fallback never counts as native success.

### Instrumentation overhead calibration

`bench.py overhead` does this with the scene itself as the observer. For a real game, use an ABBA sequence of identical on/off builds and scenes, at the same fixed
clocks, thermal/power conditions and duration. Off = build without `bench-measure`.
On = feature enabled; no cycles or synchronous GPU-drain timing. Use the same
independent observer for both (e.g. external high-frame-rate capture, or identical
existing diagnostic-label sampling on both); an off build cannot supply events
from an absent instrument. Measure game/native cadence and lows in both, record
absolute and percentage changes, memory cost and observer limitations. Do not
subtract an assumed overhead. The ordinary comparison command intentionally rejects
different instrumentation metadata.

If detailed capture/recorder profiling is necessary, enable one thread's cycle
parts at a time, pin its core, collect CALIBRATION entries, retain raw and adjusted
counts and DROPPED readings, and repeat the on/off calibration. Phase sampling
likewise requires an actual extension sampler and disclosed interval. Treat
`sceGxmFinish` mode 2 as a serialized diagnostic experiment, not normal-throughput
evidence. Host instruction counts do not predict Vita costs.

## Evidence gates

### Optional transport: ge-vita-companion

`bench.py` uses it for everything above. It can also fetch a recording made by hand; any other way of copying the
file works equally well. No build, host test or CI job needs it or a Vita.

```sh
export GE_VITA_COMPANION="${GE_VITA_COMPANION:-../ge-vita-companion}"
python "$GE_VITA_COMPANION/tools/vitactl.py" status      # exit 4: report as not run
python "$GE_VITA_COMPANION/tools/vitactl.py" download ux0:data/nativeres/bench.tsv local/bench.tsv
```

Transfer and poll nothing during the warmup and the sample: FTP uses the Vita's CPU, storage and Wi-Fi.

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

Evidence so far, all from [generated scenes on one console](verification.md#physical-vita):

- [x] Patch-off and patch-on cross-build using installed SDKs, upstream scripts and
      pinned nightly; feature-off symbols absent, feature-on present, ELF linkage checked.
- [x] File export, buffer identity pairing, clock and firmware metadata, event counts
      and no loss or errors.
- [x] Native/fallback transitions, repeats and 20/30/60-FPS scenes.
- [ ] Match successful setbuf callbacks to externally observed display changes;
      report physical latency separately, or leave unavailable. Needs a camera or a capture device.
- [x] Overhead of the recorder, repeated, in a scene that misses 60 fps.
- [x] Game rate and draw time of stock Adrenaline in the same scene. Stock Adrenaline has no
      native frames to count.
- [ ] The same comparisons, lows, tails and latency with real games.
- [ ] Check proposed system goals (95% average/cadence, 90% low, ≤one game frame
      added latency) only with matched full-system evidence. These remain targets.

Vita3K was investigated: official build 4691 (`8041ef142`), the one this ecosystem
uses, leaves sceCompatStart,
sceCompatReadShared32 and sceCompatLCDCSync unimplemented. This NativeRes plugin
depends on Adrenaline/ScePspemu, so it has no supported standalone Vita3K execution
path. No emulator/device performance is claimed; host platform-call tests and real
target builds provide the applicable software verification.
