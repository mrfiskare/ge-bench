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
cargo run -- import ge-gxm metadata.tsv conformance.log run.tsv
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
| capture | `cpu`, `run`, compound `copy`, `stream`, `walk`, `free`, `ours`, `draws`, `verts`, `cmds`, `dropped` | Process elapsed vs thread CPU clocks separated; compound copy KiB converted to bytes; dropped means capture-event loss, not display drops. |
| render | `frames`, `fallback_frames`, `cpu_frames`, `moved_on_frames`, `avg_total`, `avg_textures`, `avg_decode`, `begin`, `loop`, `convert`, `indices`, `end`, `gpu` | Read-and-reset aggregate windows. `gpu` becomes finish-wait; missing unless metadata explicitly provides `gpu_measure=1` or `2`. |
| diagnostics | Three `GAME/DRAWN/LOW`, `HELD/SKIP/GAP`, `CPU/MAX/SWAP` lines | Quantized, rounded label observations. `label.legacy_low` is preserved, not redefined as ge-bench's low. Manual transcription is supported; OCR is not supplied. |
| live | Optional patch `gb1` records, terminated by `gb1<TAB>end<TAB>0<TAB>0` | Raw game and display-setbuf events, plus local queue-to-setbuf durations. Missing terminator, overflow or pairing/clock errors fail. |
| ge-gxm | `CASE ... scale=... mismatches=... rc=... iterations=... elapsed_us=...`, `SUITE cases=... failed=...` | Pinned public app grammar; selects metadata resolution, requires complete successful suite, keeps render/sync/readback batch means. |

Replay Duration values normalize to milliseconds, so crossing a printed unit threshold
cannot split one metric into two groups or invalidate an otherwise equivalent comparison.

The render adapter assumes complete independent report windows: do not concatenate
repeated polls of the same snapshot. `convert`/`indices` may be disabled upstream;
their printed zero is not proof of no work. Set metadata `drawtiming=on` only when
enabled; otherwise convert/indices import as missing. `cpu_frames` is a
classification counter; do not add it to `fallback_frames` as a disjoint total.
All timings in a zero-frame render window are missing. ge-gxm comparisons retain
per-case iteration counts in metadata and reject differing batch sizes or duplicate cases.
`hashed_kb_per_frame`, `texture_kb` and `arena_kb` are imported as aggregate byte
observations (×1024), retaining the upstream KiB quantization. They are not summed
as cumulative allocation deltas. Means of upstream window averages remain means
of those observations, not reconstructed frame-weighted distributions.

Additional supported render fields: lookup/tex_begin/tex_hash/palette/avg_refresh
durations; free_user_kb/free_cdram_kb/pool_kb byte gauges; decodes/refreshes/evictions/
target_evictions/create_failures/pool_waits/reserve_failures deltas; draws_per_frame,
gxm_draws_per_frame, tex_finds/tex_scans, vertex_reserves/fragment_reserves/
fragment_kept/vertex_reserves_saved averages; heap_allocations/heap_failed/
heap_bad_frees cumulative snapshots and heap_peak bytes. Snapshots are never summed.

Live format (no private paths or memory addresses):

```text
gb1<TAB>game|native|repeat|fallback<TAB>timestamp_us<TAB>frame_id
gb1<TAB>seen<TAB>timestamp_us<TAB>frame_id
gb1<TAB>queue_latency<TAB>duration_us<TAB>frame_id
gb1<TAB>capture_cpu|capture_run|capture_copy|stream_wait|recorder_busy<TAB>duration_us<TAB>frame_id
gb1<TAB>copy_bytes<TAB>bytes<TAB>frame_id
gb1<TAB>end<TAB>0<TAB>0
```

Before these the recorder writes `env<TAB>cpu_mhz|gpu_mhz|bus_mhz<TAB>lowest<TAB>highest`, the clocks it read
during the sample. The import fails if one changed, or differs from the metadata. Files without them are accepted.

The live adapter requires `boundary=display-setbuf` for the supplied patch. `game` uses `psp-system` /
`game`; display events and latency use `vita-process` / `display-setbuf`. Latency
is queue-call entry to successful display-buffer callback return, not input-to-photon
or game-flip latency. No cross-processor subtraction is performed. A different
boundary template is rejected rather than relabelling the observation.
`seen` is the `game` flip on the Vita's clock, when the plugin learned of it. The importer accepts and skips it;
`tools/games.py` uses it for the age of a picture (docs/real-games.md).
Every display event must be immediately paired with its queue_latency row of the
same ID; orphan, missing and malformed pairs fail. Unknown gb versions fail.

Phase sampling and PMU cycle profiles have no verified public text exporter in the
inspected NativeRes fork. They are inventoried, not assigned an invented format.
An extension can emit `aggregate` rows in `count` or `cycles` with per-core/thread
clock names. Retain calibration and dropped-reading counts; never equate phase
sample counts with exact durations.

## Use from the other repositories

ge-bench holds the runner, the schema and the comparisons; ge-gxm keeps its conformance suite and log format.
Nothing here is linked into a sibling, and no sibling needs ge-bench to build or test.

| Repository | Before and after a change |
|---|---|
| ge-gxm, ge-fast | `bench.py gxm --rebuild` before and after, or `--vpk FILE --build SHA` for a finished build; then `bench.py compare`. Checks parity between the Vita and Vita3K, too. |
| ge-capture, ge-cache, ge-present | Emit schema v1 as below, or record the whole pipeline with `bench.py live`. |

The [agent guide](../AGENTS.md) describes the commands. These are the parts underneath, for files of your own:

```sh
ge-bench merge all.tsv run-1.tsv run-2.tsv      # repeated runs with identical metadata
ge-bench gate before.tsv after.tsv 5            # nonzero exit if something is more than 5% worse
ge-bench parity vita.tsv vita3k.tsv             # same cases completed; times are not compared
```

Choose the percentage above the spread of repeated runs of one build. Changes of a time by less than 0.05 ms are
never a regression. `build` and `package` may differ between the
two sides; firmware, clocks, scene and settings may not.

## Producer extension contract

The public ge-gxm CASE/SUITE adapter above needs no ge-gxm checkout. For additional
metrics, ge-gxm and future capture/cache/fast/present implementations use schema v1:

1. Keep using its own corpus runner; convert its result output to schema v1.
2. Provide run metadata once, then emit duration/counter/event rows as available.
3. Use explicit names such as `render_readback_e2e` for render + synchronization +
   transfer, `cpu_submit` for CPU submission, `gpu_execution` only for actual GPU
   timing, with a real clock domain. Do not equate these measurements.
4. Emit presentation events only with stable frame identity, native/fallback status,
   an identified boundary and loss detection. Missing metrics remain missing.
5. `future_producers_roundtrip_all_optimization_categories` tests this contract across
   all optimization categories and rejects mixed metric semantics. `Run`/`Record` suffices; no trait,
   FFI ABI, callbacks or SDK types need to be standardized.

PPSSPP `.ppdmp` is not a telemetry format and is not a NativeRes dump. Use PPSSPP's
existing playback for it. No second decoder, renderer, or corpus runner is supplied.
