# Acceptance verification record

**SOFTWARE COMPLETE — HARDWARE VALIDATION DEFERRED.** This supersedes the initial
completion claims at `ebad4fcddfefc8eec11979bdc6aa00398b060019`. The commit containing
this record identifies the audited implementation; publication/CI evidence for
that exact SHA is reported in the final completion message and GitHub Actions.
See the [complete requirements matrix](acceptance.md) and [coverage matrix](optimization.md).

## Revisions and environment

| Input | Revision / actual use |
|---|---|
| NativeRes fork | `5c03e693327a610ec3e5d043643c4cb1ef32e53b`; isolated clone, patch, host replay and real targets |
| NativeRes upstream reference | `8d19c9562686d58da42218077b401f1b6f23050e`; original source inventory |
| ge-gxm public source | `f604b2dc19e31295931fec64c4b967ff179b4692`; public CASE/SUITE grammar and tooling inspected, never a build/runtime dependency |
| PPSSPP | `de655576d26d54aa77f820d5640f9a13cd5d3197`; isolated headless build and original runner |
| PPSSPP CI corpus | `1e75daa95397a0fded0f9df568688f4202aaa7a0`; 52 cases |
| PPSSPP-framedumps | `e94a1c214cbda54ec8c9cb8d8a35734239760030`; separately acquired one lighting dump + PSP reference |

Host: Ubuntu WSL2 x86_64, uncontrolled/unmeasured clocks; Rust
`1.101.0-nightly (21b707e3f 2026-09-30)`, Cargo `1.101.0-nightly`, pinned
`nightly-2026-10-01`. VitaSDK GCC 10.3.0 and PSP GCC 15.2.0 were already installed
outside PATH. Rust source/rustfmt/clippy were present. No SDK installation or global
configuration change was needed. No Docker executable was found; native installed
SDKs suffice. Default host package minimum remains Rust 1.88 (also a CI matrix entry).

## Commands and observed results

Commands below use Linux/WSL shell syntax, from ge-bench root except noted.
`NATIVERES_ROOT=target/audit-native` refers only to the disposable pinned clone.

| Status | Command | Observation |
|---|---|---|
| PASS | Initial `cargo test --workspace --locked` at ebad4fc | 28 tests: 24 measurement + 4 CLI |
| PASS | `cargo fmt --all -- --check` | Owned crate formatted |
| PASS | `rustfmt --edition 2021 --check patches/bench_measure.rs tools/native_fixture.rs` | Optional Rust sources formatted |
| PASS | `rustfmt --edition 2021 --config skip_children=true --check tools/patch_harness.rs` | Harness formatted |
| PASS | `cargo clippy --workspace --all-targets --locked -- -D warnings` | No owned warnings |
| PASS | `cargo test --workspace --locked` | 36 tests: 31 measurement + 5 CLI; zero failures |
| PASS | `cargo test --release --workspace --locked` | Same 36 pass |
| PASS | `cargo run -- report examples/synthetic.tsv` | Golden synthetic Markdown |
| PASS | `cargo run -- report examples/synthetic.tsv examples/synthetic.tsv` | Compatible comparison |
| PASS | `cargo run -- summary examples/synthetic.tsv` | Versioned machine-readable summary |
| PASS | `cargo run -- patch-test target/audit-native all` | 12 process-isolated actual recorder→import→validate→report scenarios |
| PASS | `RUST_MIN_STACK=16777216 CARGO_TARGET_DIR="$PWD/target/nativeres" cargo test --manifest-path target/audit-native/Cargo.toml -p nativeres-core --quiet` | 819 pass, 1 upstream ignored; 3 pre-existing unused-mut warnings |
| PASS | `python3 tools/verify-replay.py target/audit-native` | 6 generated workloads × 4 modes × independent A/B; upstream CPU/raw six-scene regression |
| PASS | `python3 tools/verify-native.py target/audit-native` | Patch applies; actual PSP/Vita builds off/on; artifacts and linkage verified |
| PASS | `python3 tools/verify-software.py --native target/audit-native --targets` | Consolidated 12-group session, JSON statuses and logs |
| PASS | `PPSSPP_HEADLESS="$PPSSPP/build/PPSSPPHeadless" python3 frametests.py frametests/frametests.json --jobs 4` in disposable PPSSPP | 52 tests, 0 failures, 0 errors, 0 new references |
| PASS | Same upstream script with `target/audit-corpus/verify.json --jobs 1` | 1 acquired lighting case vs PSP suffix reference, 0 failures/errors/new references |
| DEFERRED | Physical Vita rates, overhead, scanout and latency | Explicit final-integration evidence gate; no maintainer work required now |
| UNSUPPORTED | NativeRes under available Vita3K | SceCompatStart/ReadShared32/LCDCSync are unimplemented; no ScePspemu path to execute this plugin |

The host tests exercise all six CLI adapters with faithful synthetic records and
malformed inputs, roundtrip outputs, future producer records, clock/identity
validation, raw/aggregate distinctions and golden reports. The recorder tests
execute the **real module**, upstream `LogRing` and formatter with deterministic
platform calls. They include wrap, warmup/end exclusion, repeated/reused buffers,
fallbacks, failure/reordering/missing callbacks, overflow/full FIFO, partial/failed
I/O, and 1,800 sampled frames with all stage fields. Successful exports feed the
production parser/reporter; failures must be rejected. This is not hardware evidence.

## Physical Vita: ge-gxm log collection

Run on 2026-12-18 on one console through the
[optional transport](protocol.md#optional-transport-ge-vita-companion), with
VitaCompanion 1.12 loaded and no `vitactl` traffic for the first 120 seconds after launch.
This is separate from the host results above.

| Status | Check | Observation |
|---|---|---|
| PASS | `vitactl.py status` | Exit 0; exit 4 with an unreachable address |
| PASS | `vitactl.py run-app` with the ge-gxm suite, command as in the protocol | `INIT rc=0`, `SUITE cases=226 failed=0`, `DONE rc=0 cleanup=0`; app uninstalled afterwards |
| PASS | `vitactl.py download` of the same log | Same SHA-256 as the copy `run-app` saved |
| PASS | ge-gxm adapter on that log, grammar only | 113 records accepted at each of 480×272 and 960×544, using placeholder metadata; output discarded |
| NOT RUN | Import and report as a Vita run | Firmware and clocks of the console were not recorded, and a Vita run requires them |
| NOT RUN | NativeRes `bench-measure` recording | Needs the owner to install the plugin, set the clocks and start the scene |

ge-gxm revision `9aad1798ae6960fe7a4c809a833de5b37d16a880`, package SHA-256
`3828435c283ca76ea3eb6e071e6985a728182417249cda78d4b0933da027253c`. No device timing
is reported here, and every NativeRes hardware gate in the protocol stays open.

## Target integration

The initial build exposed the installed Vita ld's missing `--section-ordering-file`.
`patches/vitasdk-linker-compat.patch` preserves the selected hot-section ordering
using GNU ld's augmenting script syntax. The verification helper applies it only
when needed, in the disposable clone, to **both** variants. Upstream's PSP relocation,
panic-path and module-info checks still run, followed by vita-elf-create and
vita-make-fself. The same pinned nightly and upstream `scripts/build-plugin.sh`
are used. New `BENCH_MEASURE=1` enables the optional Cargo feature reproducibly.

| Artifact | Off | On |
|---|---:|---:|
| Embedded PSP `nativeres.prx` | 27,886 bytes | 27,886 bytes, identical SHA-256 |
| Vita `adrenaline-native-res.suprx` | 802,146 bytes | 805,691 bytes |
| Vita linked `nativeres.elf` | 2,116,348 bytes | 2,120,800 bytes |
| Unresolved ELF symbols | 0 | 0 |
| `bench_measure` module symbols | Absent | Present |

PRX SHA-256 in both variants:
`3f22f5dc15e5a0ff9ac7b74d58a6a0bfa43c9605ebb4efcffe6f75504f6d87ba`.
SUPRX off: `0967cebf9419069b522ea6a2b8830c4bf5c2aa701d40bd0e8ca3e0f9f36e120b`;
on: `799442964ef766b074110b01fbd1a6abb9b8019010afb22f50d0bc57fc3612d9`.
Local `target/native-builds/results.json` retains all hashes. Binaries are ignored,
not published. Feature-on reserves 1 MiB of bounded rings; it allocates no heap
objects and does no storage I/O during sampling. Device CPU overhead is unmeasured.

## Replay and corpus boundaries

Six generated workloads: rectangle, two lists, textured rectangle, eight draws
reusing one texture, eight draws alternating two resources, and 256 textured draws.
All use NativeRes's snapshot/dump writer and existing replay. The generator now
sets framebuffer/scissor state; resulting images are nonempty. Expected description
hashes and diff values are committed in `tests/fixtures/expected*.txt`. The synthetic
black reference is only a deterministic diff baseline, not a PSP image oracle.
CPU and `--raw --twice` paths both pass; no private-game NativeRes corpus is claimed.

Each benchmark: 2 discarded process-isolated batches, 5 sample batches, 1,000
upstream iterations/batch; modes walk/stats/produce/full. Replay removes experiment,
cycles, lights and texgen environment overrides. Input SHA-256, producer revision,
mode and actual wall windows are recorded. Batch averages never yield game/native
frametime percentiles. Representative full-mode A observations on this host:

| Workload | Mean batch mean | Worst batch mean | Warmup / sample wall window |
|---|---:|---:|---:|
| Rectangle | 0.00428 ms | 0.00440 ms | 39 / 104 ms |
| 256 textured draws | 0.04556 ms | 0.04860 ms | 123 / 309 ms |

These are real host observations on synthetic inputs, with uncontrolled clocks,
not Vita frame rates or an optimization claim. Reruns vary; machine-readable outputs
are generated locally. Instrumentation overhead and genuine stock comparisons are absent.

PPSSPP was built in an isolated clone using CMake HEADLESS/HEADLESS_CROSS,
NO_OPENGL, USING_X11_VULKAN=OFF, bundled PNG/zstd, USE_FFMPEG=OFF and USE_DISCORD=OFF.
The Linux ANY_GL config was gated on `!defined(NO_OPENGL)` in that clone only.
Existing local submodule objects were reused; no reference checkout was edited.
The large framedump repository was fetched partially, acquiring only one selected
dump/reference pair. The first custom config omitted compare-suffix and generated
a new reference: that run was **not** counted as validation. The corrected `psp`
suffix comparison passed with zero new references. No assets are redistributed.

## Measured host implementation improvement

`markdown` now indexes B's summary in a BTreeMap instead of rescanning every B row
for every A row: lookup complexity changes from quadratic to logarithmic per row.
A 10,000-counter comparison is covered by a deterministic correctness test.
Release CLI comparison against ebad4fc, same generated input, stdout discarded,
one warmup plus five measured process runs on the same uncontrolled WSL host:

| Version | Wall times (ms) | Median |
|---|---|---:|
| ebad4fc | 153.807, 152.406, 155.769, 165.009, 160.495 | 155.769 ms |
| Audited implementation | 55.347, 55.828, 55.803, 55.712, 55.881 | 55.803 ms |

Median reduction: 99.966 ms (64.2%) for this **host report-generation workload**.
This does not imply a NativeRes/device speedup. Additional map storage trades memory
for fewer comparisons; no allocation reduction is claimed for the report generator.

## Hotfixes and publication hygiene

- Fixed replay-unit changes splitting a metric; normalized to ms and checked returned run count.
- Separated capture thread CPU time from process elapsed time; disabled vertex timers are missing.
- Rejected mixed metric units/kinds and incomplete/orphaned live latency pairs/versions.
- Added observable capture/copy/queue/recorder data and upstream resource snapshots without
  inventing GPU timestamps, utilization, cache ratios or drop counts.
- Added real ge-gxm CASE/SUITE adapter with completeness/failure, identity/scale and
  matching-iteration checks; empty render windows no longer imply zero measured work.
- Detected missing in-window callbacks and I/O failure; tested export through production analysis.
- Fixed relative NATIVERES_TESTS resolution before delegating upstream regression.
- Added generated multi-workload replay and valid framebuffer state, accepted synthetic baselines,
  actual target build automation, indexed comparison and CI integration coverage.

Verified public origin: `https://github.com/mrfiskare/ge-bench`; account ID 33120356.
Author/committer: `mrfiskare <33120356+mrfiskare@users.noreply.github.com>`.
The existing credential helper authorizes GitHub operations in memory; no token is
written or printed. Only scoped source/docs/test files are staged. Original NativeRes,
PPSSPP and other reference checkouts remain untouched. No release, tag, firmware,
device operation, personal logs or third-party dump is part of delivery.

Fresh clone `bf566fe7c025be2b68b0d73a3b673b5a19f4e783` passed
`python3 tools/verify-software.py`: all nine host check groups, examples and a clean
working tree. Its first Actions run passed stable and Rust 1.88 host jobs, but the
NativeRes job could not resolve a dated action ref. The workflow now supplies
`nightly-2026-10-01` through the toolchain input to the action's supported master
ref. This CI wiring failure was repaired rather than relabelled as a test pass.
Exact final remote/CI evidence accompanies the final commit report. The workflow
checks stable/minimum Rust plus pinned NativeRes replay and actual recorder tests;
target builds remain a separately verified SDK gate.
