<p align="center"><img src="docs/assets/banner.svg" alt="ge-bench banner: bar chart with a dashed frame-budget line" width="760"></p>

# ge-bench

A small, reproducible benchmark and regression toolkit that separates PSP game performance from secondary GXM rendering cost and finds the real critical path.

**Measure first. Optimize what matters.**

**Status: in use. Works on the host, in Vita3K and on a physical Vita, with generated scenes and with real games.**
Real games run unattended: God of War, Need for Speed, Medal of Honor and Daxter, see [real games](docs/real-games.md).
They have measured stock Adrenaline and builds of the fork. See the [commercial benchmark report](docs/commercial-game-benchmarks.md). ge-bench is a Rust library and CLI
without dependencies, an optional recorder patch for NativeRes, and one script that runs everything on a device.

## Quick start on a Vita or in Vita3K

```sh
python tools/bench.py doctor                          # what is ready, and what is missing
python tools/bench.py build                           # device helpers and the NativeRes recorder
python tools/bench.py gxm --rebuild                   # ge-gxm suite on the Vita and in Vita3K
python tools/bench.py live --scene fps60 --scene heavy  # record NativeRes presenting generated scenes
python tools/bench.py overhead                        # stock Adrenaline, NativeRes and the recorder compared
python tools/bench.py compare BEFORE AFTER            # fails if the later run regressed
python tools/bench.py gameplay-list                   # show the bundled commercial playbooks
```

It is made for AI agents and scripts: every command prints one JSON object and has a defined exit code. The
[agent guide](AGENTS.md) is the place to start.

The generated-scene runs wake, unlock and clean up the Vita automatically. Commercial playbooks can use
[supervised checkpoints](docs/protocol.md#commercial-gameplay-playbooks). `live` and `overhead` install their plugins for the session and then put the
console back as it was; `restore` does that after an interruption. Results go to `local/runs/`, where old ones are deleted.
The Vita is reached through [ge-vita-companion](https://github.com/mrfiskare/ge-vita-companion), and the emulator
is the official build that [ge-gxm](https://github.com/mrfiskare/ge-gxm) pins; check both out next to this
repository. The [protocol](docs/protocol.md#device-sessions) says what a session changes and how to read the results.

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
| [ge-gxm](https://github.com/mrfiskare/ge-gxm) | PSP GE → Vita GXM translation core | Paused since 29 December 2026: accurate, but too slow in heavy games |
| **ge-bench** (this repository) | Baselines, profiling and regression measurements | In use, on a real Vita with real games too |
| [adrenaline-native-res](https://github.com/mrfiskare/adrenaline-native-res) | Integration fork of NativeRes; holds the current renderer, KZODG | Feature work paused for a review, 31 December 2026 |
| [ge-capture](https://github.com/mrfiskare/ge-capture) | Low-overhead, faithful live GE capture and transport | Implemented in the fork for ge-gxm; documentation only; paused |
| [ge-cache](https://github.com/mrfiskare/ge-cache) | Graphics resource reuse and invalidation | First work merged into ge-gxm; documentation only; paused |
| [ge-fast](https://github.com/mrfiskare/ge-fast) | Measured performance patches for ge-gxm | Patches taken into ge-gxm; paused |
| [ge-present](https://github.com/mrfiskare/ge-present) | Nonblocking frame delivery and pacing | Implemented for the ge-gxm build; paused |
| [ge-vita-companion](https://github.com/mrfiskare/ge-vita-companion) | Optional access to a physical Vita for hardware checks | In use |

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

For one unattended acceptance session (Python 3, no Python packages):

```sh
python3 tools/verify-software.py
# Also exercise the actual recorder and six generated workloads through pinned NativeRes:
python3 tools/verify-software.py --native "$NATIVERES_ROOT"
```

Results are consolidated in `target/acceptance/results.json`, with per-check logs.
See the [requirements matrix](docs/acceptance.md) and [optimization coverage](docs/optimization.md).

### Practical measurement paths

- **Offline:** import NativeRes replay, capture, render-stat, diagnostic-label, live, or ge-gxm CASE/SUITE output;
  validate metadata/clock/identity, produce Markdown comparisons and versioned TSV summaries.
- **Repeatable replay:** `replay` drives an existing NativeRes binary with discarded warmup batches and
  repeated sample batches. `fixture` and `fixture-suite` use upstream's dump writer for synthetic geometry,
  multiple lists and resource workloads. `regression` delegates the existing NativeRes corpus test.
- **Live:** the [optional NativeRes patch](patches/README.md) records raw PSP flips and identity-paired
  display-setbuf callbacks, repeats/fallbacks and queue-to-callback latency in a finite 30-second window.
  It also records existing capture/copy/queue/recorder timings and copy bytes, buffers during measurement,
  and exports afterward. No renderer behavior changes are included.

- **Regression gate:** `bench.py compare` judges two stored runs. Below it, `gate BEFORE AFTER PERCENT` fails if a cadence or a stage got worse by more than
  `PERCENT`; `parity VITA VITA3K` checks that both completed the same ge-gxm cases, without comparing their times.
  [How the other repositories use these](docs/adapters.md#use-from-the-other-repositories).

Only the device commands need a Vita, Vita3K or the SDKs. The tests and CI do not.

Start with the [measurement protocol](docs/protocol.md), [source inventory](docs/sources.md),
[schema](docs/schema.md), [adapters](docs/adapters.md) and [verification record](docs/verification.md).
The actual patch passes host export/import/report tests and enabled/disabled Vita/PSP builds.
What was measured on a physical Vita, and what was not, is in the verification record.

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
