<p align="center"><img src="docs/assets/banner.svg" alt="ge-bench banner: bar chart with a dashed frame-budget line" width="760"></p>

# ge-bench

A small, reproducible benchmark and regression toolkit that separates PSP game performance from secondary GXM rendering cost and finds the real critical path.

**Status: Implemented host toolkit; physical Vita validation pending.** Std-only Rust library/CLI,
repeatable NativeRes replay benchmarking, deterministic tests and CI, offline adapters, and an optional
feature-gated NativeRes raw-measurement patch. No unfinished sibling interfaces are required.

## Purpose

Every optimization in this ecosystem needs a defensible before/after comparison. ge-bench
imports timing records from the tools that already exist (NativeRes's capture log, diagnostics label,
`replay --bench`, and optional raw device events). It validates their metadata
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
| **ge-bench** (this repository) | Baselines, profiling and regression measurements | Host implementation verified; hardware pending |
| [adrenaline-native-res](https://github.com/mrfiskare/adrenaline-native-res) | Integration fork of NativeRes; the final product | Fork · integration planned |
| [ge-capture](https://github.com/mrfiskare/ge-capture) | Low-overhead, faithful live GE capture and transport | Planned · scaffold only |
| [ge-cache](https://github.com/mrfiskare/ge-cache) | Graphics resource reuse and invalidation | Planned · scaffold only |
| [ge-fast](https://github.com/mrfiskare/ge-fast) | Measured performance patches for ge-gxm | Planned · scaffold only |
| [ge-present](https://github.com/mrfiskare/ge-present) | Nonblocking frame delivery and pacing | Planned · scaffold only |

ge-bench is independently usable while ge-gxm develops. Its future integration uses a small
[file-based adapter contract](docs/adapters.md), with no runtime link or assumed unfinished API.
Benchmark evidence may reorder subsequent optimization projects.

## Build and test

Rust 1.88+; no third-party Cargo dependencies, SDK, renderer or game data required:

```sh
cargo fmt --all -- --check
cargo test --workspace --locked
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo run -- report examples/synthetic.tsv
cargo run -- report examples/synthetic.tsv examples/synthetic.tsv
cargo run -- summary examples/synthetic.tsv
```

See `cargo run -- help` for all commands. The bundled report is **synthetic**, with no fabricated stock
baseline. Capture CPU work, GPU submit/wait, game progress and native presentation cadence remain distinct.
Stages are never summed; missing is not zero. Nearest-rank percentiles and a documented slowest-1%-mean
low apply only to raw cadence intervals, never to upstream batch averages.

### Practical measurement paths

- **Offline:** import NativeRes replay, capture, render-stat, diagnostic-label or optional live output;
  validate metadata/clock/identity, produce Markdown comparisons and versioned TSV summaries.
- **Repeatable replay:** `replay` drives an existing NativeRes binary with discarded warmup batches and
  repeated sample batches. `fixture` uses upstream's dump writer to make an authorized, synthetic rectangle
  input. `regression` delegates the existing NativeRes corpus test, with explicit missing-corpus skip.
- **Live:** the [optional NativeRes patch](patches/README.md) records raw PSP flips and identity-paired
  display-setbuf callbacks, repeats/fallbacks and queue-to-callback latency in a finite 30-second window.
  It buffers during measurement and exports afterward. No optimization changes are included.

Start with the [measurement protocol](docs/protocol.md), [source inventory](docs/sources.md),
[schema](docs/schema.md), [adapters](docs/adapters.md) and [verification record](docs/verification.md).
The patch module has a host simulation harness; its Vita cross-build, callback pairing, export,
instrumentation overhead and physical display behavior still require SDK/hardware validation.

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

GPL-3.0-or-later; see [LICENSE](LICENSE) and [THIRD_PARTY.md](THIRD_PARTY.md). The optional synthetic
dump generator adapts a NativeRes test with recorded provenance. Game data, firmware and third-party frame dumps are never committed. This is
an independent community project, not affiliated with Sony or with the upstream projects it builds on.

## Contributing

Issues and pull requests are welcome. Keep changes small and measured. Include the commands you ran and
their real output, report host, Vita3K and hardware results separately, and never commit game content or
private dumps.

## AI disclosure

AI assistance is used for project planning, documentation and development. AI-generated changes are subject to testing and review; no claim of hardware validation is made without measured evidence. Contributions and issue reports are welcome.
