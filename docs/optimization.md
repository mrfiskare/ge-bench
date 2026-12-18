# Optimization measurement coverage

Status codes: **C** = emitted by the actual optional NativeRes recorder (logic tested
on host and target artifacts built; no device observations yet); **A** = imported
from an existing upstream output; **P** = documented/tested schema producer
extension; **U** = not reliably exposed by the inspected platform/path. C is a
software capability, never a claim that physical measurements have been taken.

| Observation | Status and implementation | Exact boundary / limitation |
|---|---|---|
| Display-list capture | C `capture_cpu`, `capture_run`; A capture cpu/run | Existing per-frame elapsed work and thread CPU deltas; no utilization inference |
| Traversal | A `capture.walk`; A replay walk/stats/produce/full; P `capture.traversal` | Live walk field is sync-associated inclusive time; replay modes are alternative batches, not additive stages |
| Memory copy and bytes | C capture_copy/copy_bytes; A compound copy, hashed_kb_per_frame | Direct-copy bytes only; hash bytes are bytes examined, not necessarily copied |
| Queues and synchronization | C stream_wait/recorder_busy/queue_latency; A walk waits/pool_waits | Separate lanes; queue entry to successful setbuf return on ARM clock |
| Texture decode | A avg_decode/decodes/avg_textures/avg_refresh | Window means; texture stage includes lookup/palette work |
| Texture upload | P `texture.upload` | No reliable isolated upload duration in supported existing output; do not rename texture total |
| Resource cache hits/misses/evictions | A evictions/target_evictions/fragment_kept; P cache.hits/misses/evictions | Available reuse counters retain original names; no invented general cache-hit ratio |
| Allocations and resource use | A heap_allocations/heap_failed/heap_peak, texture/arena/free/owned bytes; P memory.allocations/resident | Heap cumulative snapshots and memory gauges are aggregates, never summed as deltas |
| Command interpretation | A capture.cmds and replay stats/full; P command.interpret | Counts/batch work available; isolated device interpreter timing requires producer extension |
| Vertex processing | A convert/indices, capture.verts; P vertex.process | Timers missing unless drawtiming=on; convert includes indices |
| Shader processing | A vertex/fragment reserve and kept counts; P shader.compile | CPU allocation/reuse observations, not GPU shader execution. GPU stage timestamps U |
| Draw submission | A draws/gxm_draws_per_frame, begin/loop/end; P draw.submit | CPU-inclusive stages/counts; not GPU execution |
| GPU waiting | A render.finish_wait with gpu_measure=1/2; P gpu.wait | ARM wait around sceGxmFinish; mode 2 serializes work; absent/off is missing |
| GPU completion | C callback implies queue readiness; P local completion duration if producer observes it | No independent GPU start/end timestamps; GPU execution time U |
| Presentation / pacing | C native/repeat/fallback and local queue latency | Successful sceDisplaySetFrameBuf return; not guaranteed scanout/photon time |
| Game-frame events | C PSP flip with unwrapped system clock; A diagnostic GAME | Observed game flips only, not verified simulation progress |
| Distinct native presentations | C stable frame ID paired with queue buffer | 960×544 only; IDs not buffer addresses, so buffer reuse is safe |
| Repeated presentations | C same native ID classified repeat | Separate from distinct native cadence; first in-window native observation seeds the interval stream |
| Fallbacks | C fallback class; A fallback_frames/cpu_frames | Sony image fallback is not CPU vertex processing; counters can overlap |
| Explicit dropped frames | A moved_on_frames (upstream render decision); P present.dropped_observed | Capture `dropped` is event loss, not display drop. ID gaps are not a drop oracle |
| Input latency, photons, CPU/GPU utilization | U in this integration | No calibrated cross-processor/input/display observation; unavailable, never estimated |

## Consumers

| Project | Ready now | Tested extension interface |
|---|---|---|
| ge-capture | capture CPU/thread time, copy bytes/time, traversal and queue waits | capture.traversal, copy.transferred, command.interpret |
| ge-cache | texture decode/hash/refresh, evictions, memory and shader reuse counts | cache.hits/misses/evictions, texture.upload, memory.allocations/resident |
| ge-fast | replay batch modes, commands/vertices/draws, vertex conversion and finish waits | vertex.process, shader.compile, draw.submit, gpu.wait |
| ge-present | game/native cadence, repeats/fallbacks, pairing, queue latency | present.dropped_observed and local presentation events |
| ge-gxm | CASE/SUITE render+sync+readback adapter; no runtime dependency | Same schema; preserve render_readback versus CPU submit/GPU execution |
| NativeRes fork | All C/A rows, finite automatic session and on/off target builds | File-based v1 rows; no runtime ge-bench link |

`future_producers_roundtrip_all_optimization_categories` exercises all P names
through production validation, serialization, comparison and reporting.
`traversal_and_resource_snapshots_keep_their_units_and_aggregation` verifies the
extended NativeRes fields. `ge_gxm_actual_case_grammar_retains_readback_boundary`
and the all-adapters CLI test validate its published grammar. Do not copy timing
hooks into nonexistent sibling implementations; their producers simply emit these rows.

No stage sum defines a critical path. Use cadence plus per-lane waits and controlled
comparisons to locate a bottleneck. Report absolute time/bytes, maxima and changes;
instrumentation and quality settings must match. Whole-system 95% average / 90% low /
one-game-frame latency goals remain proposals, not achieved performance claims.
