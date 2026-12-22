# NativeRes finite raw-measurement patch

Pinned application target: NativeRes fork
`5c03e693327a610ec3e5d043643c4cb1ef32e53b`, GPL-3.0-or-later.
The patch and new module are GPL-3.0-or-later. They add instrumentation only.
No NativeRes or ge-gxm checkout is modified by ge-bench commands.

In a **separate disposable integration checkout**, with `GE_BENCH_ROOT` pointing
to this repository:

```sh
git apply --check "$GE_BENCH_ROOT/patches/nativeres-measure.patch"
git apply "$GE_BENCH_ROOT/patches/nativeres-measure.patch"
cp "$GE_BENCH_ROOT/patches/bench_measure.rs" vita/src/bench_measure.rs
```

The small glue diff and separate module are intentionally both required. Do not
apply it to a concurrent working tree. Set up SDKs using NativeRes's existing
`docker/Dockerfile` / `scripts/build.sh` instructions. Build once normally, and
once with `BENCH_MEASURE=1 sh scripts/build-plugin.sh`. The patch exposes that
switch on the existing Cargo invocation, retaining target, linker, embedded PSP
build and pinned nightly. Unset the variable for the off build.

For installed SDKs, export `VITASDK`, `PSPDEV` and prepend their `bin` directories
and `$HOME/.cargo/bin` to PATH. Set `NATIVERES_CARGO_HOME="$HOME/.cargo"` to reuse
the existing cache. Older VitaSDK ld builds lack `--section-ordering-file`:
apply `vitasdk-linker-compat.patch` in the disposable clone in that case. It uses
GNU ld's augmenting `INSERT BEFORE .text` script for the same selected hot sections.
This changes layout, not rendering or PSP code; use the same linker patch for A/B.

Fully automated target verification from ge-bench root:

```sh
mkdir -p target
git clone https://github.com/mrfiskare/adrenaline-native-res target/audit-native
git -C target/audit-native checkout --detach 5c03e693327a610ec3e5d043643c4cb1ef32e53b
python3 tools/verify-native.py target/audit-native
```

This applies both integration files, detects old ld, invokes upstream scripts twice,
checks absent/present instrumentation symbols and zero unresolved ELF symbols, and
preserves PRX, ELF and SUPRX for each mode in `target/native-builds/`, with hashes in
`results.json`. Both target modes have passed. No firmware installation or hardware
deployment is required for software acceptance.

Feature off adds no recording calls/storage. Feature on records automatically
once per process: 30 s warmup, 30 s sample, post-window export. Restart Adrenaline
for a new sample. The output path is `ux0:data/nativeres/bench.tsv`; remove/copy
old output before the next trial to avoid mistaking it for a fresh recording.
The startup normally creates the containing NativeRes directory. Export failure
is reported through the existing user/render log; no end marker means invalid data.

**Asking for a recording.** A file `ux0:data/nativeres/bench.arm` with `TOKEN WARMUP SAMPLE` and a newline (16
hexadecimal digits, and two times in milliseconds with five digits each) starts a new recording at the next
wakeup of the log writer, once or twice a second. It discards what the recorder collected by itself. Until the
recording is there, `bench.tsv` holds `armed`, a tab and the token. A requested recording always finishes before the
next request is read, and each token is obeyed once. `bench.py games` uses this to measure one scene of a game.

Three SPSC rings (256 KiB game, 512 KiB capture stages, 256 KiB display) reuse
NativeRes `LogRing`, not its racy render
text ring. The display thread publishes a bounded 16-slot FIFO of buffer identities
**before** submitting (callback may run before submission returns). The callback
validates identity and records after successful setbuf. A failed queue, unmatched
buffer or overflow poisons the run. Callback execution is assumed serialized by
the existing GXM display callback; pairing held in the recordings on hardware. Game time
is unwrapped separately, without equating PSP and ARM clocks. Game/native IDs are
not used to infer missing state-changing work or to change frame delivery.

Two more things happen only with the feature on. The recorder keeps the console awake, because the Vita locks
and suspends a game nobody plays, and NativeRes's first-start chooser stays closed, because it would wait for a button. It also
reads the CPU, GPU and bus clocks on every 30th game flip and writes their range first.

Export uses the existing low-priority log-writer wakeups and occurs only after the
recording window plus a one-second margin. If the scene stops producing capture
log wakeups, keep it running or resume it long enough to export. The file groups
game and display records; order across those independent lanes is immaterial.
Partial writes are handled; a complete end marker is required by the importer.

Host verification of the **actual module** against NativeRes's real ring/formatter,
with simulated syscalls (not Vita ABI verification):

```sh
cargo run -- patch-test "$NATIVERES_ROOT" all
```

Thirteen process-isolated scenarios exercise recordings on request, warmup exclusion, PSP wrap, native/repeat/
fallback classification, local latency, partial writes, ring overflow, clock reset,
buffer mismatch, FIFO full, failed/late/reordered/missing callbacks, file-open/write
failure and 1,800 sampled frames with all stages. Successful output passes the
production importer, validator, Markdown and TSV summary; poisoned output fails.
`tools/bench.py build` and `live` do all of the above and record on a Vita; see the
[protocol](../docs/protocol.md#device-sessions). This is a measurement path, not an optimization or a certified physical scanout profiler.
