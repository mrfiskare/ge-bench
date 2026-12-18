# Timing-source inventory

Inspected NativeRes fork: `5c03e693327a610ec3e5d043643c4cb1ef32e53b`.
Paths below are relative to that repository. Also inspected upstream/reference
`8d19c9562686d58da42218077b401f1b6f23050e`. No reference checkout was modified.

| Source / events | Units and clock | Processor / lane | Overlap, precision and caveats |
|---|---|---|---|
| `core/src/game_fps.rs:194–247`: GAME, DRAWN, HELD, SKIP, LOW, GAP, CPU, MAX, SWAP | PSP completed count sampled on ARM; `now_us` process time; CPU tenths-ms, GAP integer ms, rates rounded | Vita ARM display thread | Drawn = changed shown frame number; held = same number; skipped = ID gap, capped 1000 per transition. Gaps quantized to 16,683 µs refreshes, rounded to 0.1 ms in a 600-gap ring; low uses floor(N/100), at least one. Label is not raw presentation evidence. |
| `vita/src/display_hooks.rs:974–990`: diagnostics pass | Process microseconds (`sys::now_us`) | ARM display, before final display scene completes | Not vblank or callback time; CPU render and prior queue wait refer to different portions/passes. |
| `core/src/bench.rs:122–158`; `replay/src/main.rs:955–989` | `std::time::Instant` elapsed / runs; Rust Duration output; optional low-32-bit x86 TSC cycles | Host replay thread | Walk/stats/produce/full are alternative whole workloads, not independent additive stages. Includes snapshot reload and in-memory block copies, excludes slow live PSP reads. Batch mean, no per-run samples. |
| `core/src/phase.rs`: capture `NAMES` and `recorder::NAMES` | Sample counts of relaxed phase markers; sampler interval depends on extension | ARM capture and recorder, sampled by another core | Two parallel lanes; nested phase entry replaces current phase then restores it. Cache-line-separated markers only enabled with instrument + ENABLED. No verified stock sampler/export command. |
| `core/src/cycles.rs`: 32 named parts including jobs, copies, walk, plain, prims, direct, calibration | Callback-provided per-core 32-bit PMU cycles/events | ARM capture or recorder pinned to one core | Nested inclusive parts; do not sum. Explicit MEASURED mask and registered clock required. >=2^30 readings dropped. CALIBRATION measures empty-part syscall overhead; total counters can wrap. Measuring all ~13,000 parts/frame previously slowed capture enough to skip frames. |
| `core/src/stats.rs`, `core/src/report.rs:41–232`: lists, cmds, draws, verts, cpu reasons, dropped, shown, etc. | Counts, bytes/KiB and a few explicitly suffixed durations | Capture/recorder counters | Workload/correctness observations, not GPU timings. CPU vertex-decode fallback is not the same as Sony scaled-image fallback. |
| `vita/src/capture.rs:2136–2262`: dt, cpu, run, copy, walk, syncs, copier | PSP system microseconds for dt/GE sync; Vita process µs for cpu/copy; thread CPU µs for run | PSP MIPS clock + ARM capture/recorder/copier | Two uncalibrated processors. dt printed at 0.1 ms precision; nested/parallel waits and CPU work. Some values cumulative. Keep raw PSP and ARM domains separate. |
| `vita/src/render_stats.rs:523–779`: avg_total, textures, decode, begin, loop, convert, indices, end, gpu | ARM process µs / report frames; integer averages | ARM display/texture worker, async GPU | Read-and-reset snapshots are racy upstream. Convert contains indices; textures contains lookup/palette; begin may wait for GPU. Disabled timing can print zero. No per-frame distribution survives aggregation. |
| `vita/src/frame_loop.rs:846–853,927–945`: GPU drain timing | ARM wall µs around `sceGxmFinish` | ARM display waits for GPU | Mode 1 can include earlier queued work; mode 2 drains before scene, loses normal overlap. Neither is GPU timestamp measurement. total includes enabled waits. |
| `vita/src/display_hooks.rs:423–435,758–777` | ARM process µs (optional patch) | Display producer / GXM callback consumer | Queue accepted can precede callback by many frames. Successful `sceDisplaySetFrameBuf` is a display-submission boundary, not photons. Patch pairs buffer/ID in bounded FIFO, rejects mismatch/overflow, measures local queue-to-setbuf latency. |
| `vita/src/log.rs`, `render_log.rs`, `user_log.rs` | Log transport, not measurement clocks | Capture SPSC ring → low-priority writer; renderer ring; startup log | Capture ring 64 KiB, drops counted, extension transport only. Render ring 40 KiB, 255-byte lines can truncate/interleave. Startup file outside frame loop. Never timestamp arrivals on host as device event time. |

## Actual activation mechanisms

`core/Cargo.toml` exposes `instrument`; `replay/Cargo.toml` enables it. Host replay
actually reads `NATIVERES_EXPERIMENT`, `NATIVERES_CYCLES`, `NATIVERES_LIGHTS`, and
`NATIVERES_TEXGEN_RUNS` (`replay/src/main.rs:233–263`). ge-bench's repeat runner
removes all four overrides and records experiment zero. It does not expose a
quality-reducing optimization experiment as a benchmark variant.

`liveprofile`, `livecycles`, `benchexp`, and `gputime` names occur in comments;
the corresponding debug-command handlers are **not present** in the inspected fork.
`vita/src/ext.rs:1–7` states the stock plugin registers no extension. A development
extension must set phase ENABLED, register a cycle clock, select MEASURED masks, and
provide the sampler/transport. Merely enabling `instrument` does not start profiles.
`debug-hooks` is a separate compile-time feature and has registered callback APIs
in `core/src/debug_hooks.rs`; low-32-bit process times need wrap handling.

## PPSSPP references

At `de655576d26d54aa77f820d5640f9a13cd5d3197`, `GPU/Debugger/RecordFormat.h`
defines `PPSSPPGE`, versions 2–6 (Snappy before v5, zstd from v5), command records
and version-4 expanded header. `Record.cpp:194–234` writes compressed command and
payload buffers. Dumps contain rendering inputs, not game-performance timestamps.
`Common/Profiler/Profiler.h` uses opt-in per-thread rings and exclusive per-category
totals; this is an instrumentation-style reference, not a component copied here.

The framedump remote is verified at `e94a1c214cbda54ec8c9cb8d8a35734239760030`.
The original incomplete reference clone was left untouched. A disposable partial
clone supplied one lighting dump/reference pair; PPSSPP's own runner compared it
successfully. Separately, its 52-dump CI corpus passed. No third-party data is redistributed.

## ge-gxm and audit additions

At `f604b2dc19e31295931fec64c4b967ff179b4692`, `app/main.c::render` measures
`sceKernelGetProcessTimeWide` around repeated reset/start/gpu_render calls. The CASE
line includes `iterations`, `elapsed_us`, scale, mismatches and rc. Pixel comparison
is outside that timed region; GPU synchronization and readback are inside it.
`import_ge_gxm` preserves this batch boundary, checks CASE/SUITE completeness, and
never calls it GPU execution or physical-Vita performance. Reported upstream
conformance counts in its README are historical claims, not ge-bench test results.

The finite patch now also exports already-computed capture cpu/run/copy,
capture-to-recorder wait, recorder busy and direct-copy bytes. `run` is Vita
**thread CPU** time, not process elapsed time. The capture log adapter imports
the `walk=a/b/cms` compound field as traversal/copies-wait/stream-wait local
durations, and `copy`, `stream`, free/owned memory. Renderer resource counters,
shader reserve/reuse counts and heap cumulative snapshots retain their respective
aggregate/delta semantics; they are not inferred cache hit ratios or GPU shader times.
