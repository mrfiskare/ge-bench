<p align="center"><img src="docs/assets/banner.svg" alt="ge-bench banner: bar chart with a dashed frame-budget line" width="760"></p>

# ge-bench

A small, reproducible benchmark and regression toolkit that separates PSP game performance from secondary GXM rendering cost and finds the real critical path.

**Status: Planned · scaffold only.** This repository currently holds documentation and an implementation
prompt. No code, tests, CI or releases exist yet.

## Purpose

Every optimization in this ecosystem needs a defensible before/after comparison. ge-bench
imports timing records from the tools that already exist (NativeRes's capture log, diagnostics label,
cycle and phase profiles, `replay --bench`, and ge-gxm's validation output). It validates their metadata
and units, and produces compact Markdown tables plus a simple machine-readable summary. It keeps game
FPS, distinct native frames presented, frametime percentiles, fallbacks and per-stage costs apart, so that
overlapping stages are never summed into a fake total.

## Scope and non-goals

- **In scope:** a std-only Rust CLI/library for importing, validating and comparing records; a
  documented measurement schema other projects can emit; a repeatable device scene protocol; deterministic
  tests on synthetic records; optional narrow instrumentation patches for the fork when an event is missing.
- **Non-goals:** a second renderer, a profiler UI, a telemetry framework, a new binary dump format, or
  any fabricated stock-Adrenaline baseline.

## Ecosystem position

The ecosystem draws PSP games at the Vita's native 960×544 with GXM, alongside Sony's untouched PSP GE
(dual rendering), in an optimized fork of [NativeRes](https://github.com/Divi-0/adrenaline-native-res).

| Repository | Role | Status |
|---|---|---|
| [ge-gxm](https://github.com/mrfiskare/ge-gxm) | PSP GE → Vita GXM translation core | In development |
| **ge-bench** (this repository) | Baselines, profiling and regression measurements | Planned · scaffold only |
| [adrenaline-native-res](https://github.com/mrfiskare/adrenaline-native-res) | Integration fork of NativeRes; the final product | Fork · integration planned |
| [ge-capture](https://github.com/mrfiskare/ge-capture) | Low-overhead, faithful live GE capture and transport | Planned · scaffold only |
| [ge-cache](https://github.com/mrfiskare/ge-cache) | Graphics resource reuse and invalidation | Planned · scaffold only |
| [ge-fast](https://github.com/mrfiskare/ge-fast) | Measured performance patches for ge-gxm | Planned · scaffold only |
| [ge-present](https://github.com/mrfiskare/ge-present) | Nonblocking frame delivery and pacing | Planned · scaffold only |

Development order: ge-gxm completion → ge-bench → adrenaline-native-res integration → ge-capture → ge-cache → ge-fast → ge-present → final integration and hardware validation in the fork. Benchmark evidence may reorder the optimization projects. No project's core tests may depend on a later project existing.

## Build and test

Nothing is implemented yet. The implementation session is expected to add a Cargo workspace whose
host tests run with plain `cargo test` (no SDK, device or game data), plus documented import commands for
real NativeRes / ge-gxm output. Until then there is nothing to build.

## Acceptance criteria

- A working CLI produces a comparative report from real supported input (stock Adrenaline, upstream
  NativeRes, the fork with ge-gxm, later variants).
- Deterministic tests cover percentiles, the 1% low definition, missing versus zero data, invalid
  timestamps, duplicate frame IDs, native versus fallback frames, mixed 20/30/60 FPS, incompatible
  metadata and overlapping stages.
- The sample report is explicitly synthetic. Hardware performance stays marked unverified until it is
  measured.

The full implementation brief, including the shared engineering rules, is in
[initial-one-shot.md](initial-one-shot.md). The verified upstream sources are listed in
[docs/references.md](docs/references.md).

## License and attribution

GPL-3.0-or-later; see [LICENSE](LICENSE). No third-party code is included at the scaffold stage. Code
later adapted from NativeRes (GPL-3.0-or-later) or PPSSPP (GPL-2.0-or-later) will keep its notices and
record its source revision. Game data, firmware and third-party frame dumps are never committed. This is
an independent community project, not affiliated with Sony or with the upstream projects it builds on.

## Contributing

Issues and pull requests are welcome. Keep changes small and measured. Include the commands you ran and
their real output, report host, Vita3K and hardware results separately, and never commit game content or
private dumps.

## AI disclosure

AI assistance is used for project planning, documentation and development. AI-generated changes are subject to testing and review; no claim of hardware validation is made without measured evidence. Contributions and issue reports are welcome.
