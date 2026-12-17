# Adapters and integration contract

ge-bench has no runtime renderer integration, target SDK requirement or ge-gxm
dependency. Producers emit schema v1, or their output is imported into it. Files
are the integration boundary. See [schema](schema.md) and [protocol](protocol.md).

## Supported NativeRes inputs

```sh
cargo run -- import replay metadata.tsv replay.log run.tsv
cargo run -- import capture metadata.tsv capture.log run.tsv
cargo run -- import render metadata.tsv render.log run.tsv
cargo run -- import diagnostics metadata.tsv label.txt run.tsv
cargo run -- import live metadata.tsv bench.tsv run.tsv
cargo run -- validate run.tsv
cargo run -- report run.tsv
cargo run -- summary run.tsv
cargo run -- report before.tsv after.tsv
```

Metadata files contain the schema header and metadata only. Never assign host
timings `platform=vita`, or claim native presentation percentiles from capture logs.
Import rejects inputs with no supported observations. Recognized malformed fields
fail; unrelated log lines and unsupported extended counters are ignored.

| Adapter | Actual supported fields | Interpretation |
|---|---|---|
| replay | `walk/stats/produce/full: <Duration> per frame, ... (<N> runs)` | Batch mean in ns/µs/us/ms/s; retains runs. No presentation percentiles. |
| capture | `frame=... cpu=...us run=...us draws=... verts=... cmds=... dropped=...` | Local capture CPU/thread times and workload counts; not presented-frame intervals. |
| render | `frames`, `fallback_frames`, `cpu_frames`, `moved_on_frames`, `avg_total`, `avg_textures`, `avg_decode`, `begin`, `loop`, `convert`, `indices`, `end`, `gpu` | Read-and-reset aggregate windows. `gpu` becomes finish-wait; missing unless metadata explicitly provides `gpu_measure=1` or `2`. |
| diagnostics | Three `GAME/DRAWN/LOW`, `HELD/SKIP/GAP`, `CPU/MAX/SWAP` lines | Quantized, rounded label observations. `label.legacy_low` is preserved, not redefined as ge-bench's low. Manual transcription is supported; OCR is not supplied. |
| live | Optional patch `gb1` records, terminated by `gb1<TAB>end<TAB>0<TAB>0` | Raw game and display-setbuf events, plus local queue-to-setbuf durations. Missing terminator, overflow or pairing/clock errors fail. |

The render adapter assumes complete independent report windows: do not concatenate
repeated polls of the same snapshot. `convert`/`indices` may be disabled upstream;
their printed zero is not proof of no work. Preserve `drawtiming` in settings, or
replace unavailable values with `-` before interpreting them. `cpu_frames` is a
classification counter; do not add it to `fallback_frames` as a disjoint total.
`hashed_kb_per_frame`, `texture_kb` and `arena_kb` are imported as aggregate byte
observations (×1024), retaining the upstream KiB quantization. They are not summed
as cumulative allocation deltas. Means of upstream window averages remain means
of those observations, not reconstructed frame-weighted distributions.

Live format (no private paths or memory addresses):

```text
gb1<TAB>game|native|repeat|fallback<TAB>timestamp_us<TAB>frame_id
gb1<TAB>queue_latency<TAB>duration_us<TAB>frame_id
gb1<TAB>end<TAB>0<TAB>0
```

The live adapter requires `boundary=display-setbuf` for the supplied patch. `game` uses `psp-system` /
`game`; display events and latency use `vita-process` / `display-setbuf`. Latency
is queue-call entry to successful display-buffer callback return, not input-to-photon
or game-flip latency. No cross-processor subtraction is performed. A different
boundary template is rejected rather than relabelling the observation.

Phase sampling and PMU cycle profiles have no verified public text exporter in the
inspected NativeRes fork. They are inventoried, not assigned an invented format.
An extension can emit `aggregate` rows in `count` or `cycles` with per-core/thread
clock names. Retain calibration and dropped-reading counts; never equate phase
sample counts with exact durations.

## Future ge-gxm adapter: intentionally minimal

No ge-gxm files were read for interface design, linked, built or modified. Its
unfinished harness and result formats are not assumed. After its interfaces settle:

1. Keep using its own corpus runner; convert its result output to schema v1.
2. Provide run metadata once, then emit duration/counter/event rows as available.
3. Use explicit names such as `render_readback_e2e` for render + synchronization +
   transfer, `cpu_submit` for CPU submission, `gpu_execution` only for actual GPU
   timing, with a real clock domain. Do not equate these measurements.
4. Emit presentation events only with stable frame identity, native/fallback status,
   an identified boundary and loss detection. Missing metrics remain missing.
5. Test the adapter against a small synthetic example and reject unsupported format
   versions. The existing ge-bench library `Run`/`Record` is sufficient; no trait,
   FFI ABI, callbacks or SDK types need to be standardized.

PPSSPP `.ppdmp` is not a telemetry format and is not a NativeRes dump. Use PPSSPP's
existing playback for it. No second decoder, renderer, or corpus runner is supplied.
