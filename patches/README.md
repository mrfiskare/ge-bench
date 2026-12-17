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
once passing `--features bench-measure` to the **existing plugin Cargo invocation**
inside `scripts/build-plugin.sh`; retain its target, linker, PSP build and nightly
settings. There is no substitute target invocation provided here. No firmware
installation or hardware deployment has been performed by this project.

Feature off adds no recording calls/storage. Feature on records automatically
once per process: 30 s warmup, 30 s sample, post-window export. Restart Adrenaline
for a new sample. The output path is `ux0:data/nativeres/bench.tsv`; remove/copy
old output before the next trial to avoid mistaking it for a fresh recording.
The startup normally creates the containing NativeRes directory. Export failure
is reported through the existing user/render log; no end marker means invalid data.

Two capture/callback SPSC rings reuse NativeRes `LogRing`, not its racy render
text ring. The display thread publishes a bounded 16-slot FIFO of buffer identities
**before** submitting (callback may run before submission returns). The callback
validates identity and records after successful setbuf. A failed queue, unmatched
buffer or overflow poisons the run. Callback execution is assumed serialized by
the existing GXM display callback; verify this and pairing on hardware. Game time
is unwrapped separately, without equating PSP and ARM clocks. Game/native IDs are
not used to infer missing state-changing work or to change frame delivery.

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

Five process-isolated scenarios exercise warmup exclusion, PSP wrap, native/repeat/
fallback classification, local latency, partial writes, ring overflow, clock reset,
buffer mismatch and FIFO full. See [protocol](../docs/protocol.md) for what still
needs SDK and physical Vita verification. This patch is a measurement path, not
an optimization or a certified physical scanout profiler.
