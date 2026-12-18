# Acceptance verification record

**Verified in software, and measured on [one physical Vita](#physical-vita) with generated scenes.** This supersedes the initial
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
| PASS | `cargo test --workspace --locked` | 41 tests: 35 measurement + 6 CLI; zero failures |
| PASS | `cargo test --release --workspace --locked` | Same 41 pass |
| PASS | `python3 tools/test_bench.py` | 8 tests: a simulated Vita is restored after an interruption at any step; cleanup, comparison, locking, JSON and exit codes, firmware version parsing |
| PASS | `cargo run -- report examples/synthetic.tsv` | Golden synthetic Markdown |
| PASS | `cargo run -- report examples/synthetic.tsv examples/synthetic.tsv` | Compatible comparison |
| PASS | `cargo run -- summary examples/synthetic.tsv` | Versioned machine-readable summary |
| PASS | `cargo run -- patch-test target/audit-native all` | 12 process-isolated actual recorder→import→validate→report scenarios |
| PASS | `RUST_MIN_STACK=16777216 CARGO_TARGET_DIR="$PWD/target/nativeres" cargo test --manifest-path target/audit-native/Cargo.toml -p nativeres-core --quiet` | 819 pass, 1 upstream ignored; 3 pre-existing unused-mut warnings |
| PASS | `python3 tools/verify-replay.py target/audit-native` | 6 generated workloads × 4 modes × independent A/B; upstream CPU/raw six-scene regression |
| PASS | `python3 tools/verify-native.py target/audit-native` | Patch applies; actual PSP/Vita builds off/on; artifacts and linkage verified |
| PASS | `python3 tools/verify-software.py --native target/audit-native --targets` | Consolidated 13-group session, JSON statuses and logs |
| PASS | `PPSSPP_HEADLESS="$PPSSPP/build/PPSSPPHeadless" python3 frametests.py frametests/frametests.json --jobs 4` in disposable PPSSPP | 52 tests, 0 failures, 0 errors, 0 new references |
| PASS | Same upstream script with `target/audit-corpus/verify.json --jobs 1` | 1 acquired lighting case vs PSP suffix reference, 0 failures/errors/new references |
| NOT RUN | Real games, physical display changes and latency | Generated scenes on a physical Vita are reported below |
| UNSUPPORTED | NativeRes under available Vita3K | SceCompatStart/ReadShared32/LCDCSync are unimplemented; no ScePspemu path to execute this plugin |

The host tests exercise all six CLI adapters with faithful synthetic records and
malformed inputs, roundtrip outputs, future producer records, clock/identity
validation, raw/aggregate distinctions and golden reports. The recorder tests
execute the **real module**, upstream `LogRing` and formatter with deterministic
platform calls. They include wrap, warmup/end exclusion, repeated/reused buffers,
fallbacks, failure/reordering/missing callbacks, overflow/full FIFO, partial/failed
I/O, and 1,800 sampled frames with all stage fields. Successful exports feed the
production parser/reporter; failures must be rejected. This is not hardware evidence.

## Physical Vita

Run on 2026-12-18 with `tools/bench.py` on one console: firmware 3.65 (HENkaku reports 3.74 to applications),
Adrenaline 8.0.2, VitaCompanion 1.12 loaded, PSP clocks 222/111 MHz. Nobody touched the console and it was not
rebooted. Everything here is a generated workload: it says how the pipeline behaves, not how games perform.

### NativeRes recordings

`bench.py live`, NativeRes `5c03e69` with the recorder patch, 960×544, 30 seconds each after 30 seconds of warmup.
The recorder read steady clocks of 444/222/222 MHz (CPU/GPU/bus). One recording per scene, no loss or pairing error.

| Scene | Game fps | Native fps | Game p99, ms | Native frames | Repeats | Fallbacks |
|---|---:|---:|---:|---:|---:|---:|
| `fps60` | 59.94 | 59.94 | 16.69 | 1798 | 0 | 0 |
| `fps30` | 29.97 | 29.97 | 33.37 | 900 | 899 | 0 |
| `fps20` | 19.98 | 19.99 | 50.06 | 600 | 1199 | 0 |
| `mixed` | 36.69 | 36.68 | 50.06 | 1100 | 698 | 0 |
| `fallback` | 59.94 | 35.95 | 16.69 | 900 | 0 | 898 |
| `heavy` | 32.12 | 32.13 | 32.14 | 964 | 834 | 0 |

The table and the overhead below were measured with SUPRX
`3f9ec68f8668a72d7d6c9fbcb22eb2e962ab7027c385a2a8d5de74f04dc97f7a`, built before the recorder's source was
formatted. `fps60` was recorded again with the build listed under Target integration: again 59.94 fps, p99
16.69 ms, 1798 frames and no repeats or fallbacks.

**Invalid:** an earlier `heavy` with 128 draws per frame. NativeRes presented only fallback frames and the recorder
marked the recording as failed, so it was rejected. The cause was not investigated.

### Overhead

`bench.py overhead`, scene `heavy`, two runs each in the order ABCCBA. The scene timed itself for 20 seconds.

| Setup | Game fps | Time to draw a frame, ms | Against stock |
|---|---:|---:|---:|
| Stock Adrenaline | 33.17, 33.17 | 30.154, 30.154 | |
| NativeRes without the recorder | 32.12, 32.12 | 31.118, 31.117 | +3.20% |
| NativeRes with the recorder | 32.12, 32.12 | 31.117, 31.115 | +3.19% |

In this scene the recorder itself costs nothing measurable. The CPU clock under stock Adrenaline was not read;
NativeRes sets 444 MHz, so the first two rows may differ in more than NativeRes's work.

### ge-gxm suite on the Vita and in Vita3K

`bench.py gxm`, two runs on each, ge-gxm `0514192`, VPK SHA-256
`cf3277329afa462708d7862d096f94e3f3ca2be0d78af5bcf54e000dbd24d458`. An application that uses the GPU ran at
333/111/222 MHz (CPU/GPU/bus) on the Vita, the same before and after. Vita3K was official build 4691 (`8041ef142`)
with Vulkan on Windows, with uncontrolled clocks.

| | Vita | Vita3K |
|---|---:|---:|
| Cases passed in each run | 226 of 226 | 226 of 226 |
| Render and readback per case at 960×544 | 12.3–91.2 ms | 102.7–207.6 ms |
| Change of a case between the runs, median / largest | 0.28% / 2.14% | 0.30% / 14.91% |
| Rank correlation of the case times between the runs | 0.98 | 0.37 |

The same 113 cases completed on both at each resolution. The rank correlation between Vita and Vita3K is 0.25 for
the first runs and 0.22 for the second, so Vita3K says little about which cases are slow on a Vita.

`compare` found no regression between two such measurements of one build on the Vita, at 5%. In Vita3K it found none
at 30% between `9aad179` and `0514192`; single cases had changed by up to 23%.

### Without a person

| Status | Check | Observation |
|---|---|---|
| PASS | `gxm`, `live` and `overhead`, each started with the Vita locked | Same results as above; overhead of NativeRes 3.20% again |
| PASS | `live` killed during a recording, then started again | The second one undid the first and recorded normally |
| PASS | The Vita afterwards | taiHEN config identical to the original; no plugin, scene, recording or test app left |

How the lock behaves, with a test application that writes a line every second:

| Situation | Observation |
|---|---|
| Launched with the screen locked | Told to suspend after 1 second, stopped after 11 to 14 |
| `screen on` before the launch | The same |
| A synthetic swipe before the launch | Runs; 8 of 8, with and without `screen on` |
| No input after the launch | Stopped after 175 seconds |
| Stick or L button held through VitaCompanion | Stopped after 175 seconds |
| Rear touch held through VitaCompanion | Still running after 237 seconds; the application reads the touch panels |

### Not run

Real games, changes of the physical display, input or display latency, and other consoles or firmware versions.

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
| Vita `adrenaline-native-res.suprx` | 802,146 bytes | 805,716 bytes |
| Vita linked `nativeres.elf` | 2,116,348 bytes | 2,120,556 bytes |
| Unresolved ELF symbols | 0 | 0 |
| `bench_measure` module symbols | Absent | Present |

PRX SHA-256 in both variants:
`3f22f5dc15e5a0ff9ac7b74d58a6a0bfa43c9605ebb4efcffe6f75504f6d87ba`.
SUPRX off: `26331f97eff027d54b4955917cb685727600eb6518eb80ef0e5f0707419c7219`;
on: `3557b107e341ee723045b9f886dbd380d8dbe33c9a58e54a80e101385cecdb4a`.
Local `target/native-builds/results.json` retains all hashes. Binaries are ignored,
not published. Feature-on reserves 1 MiB of bounded rings; it allocates no heap
objects and does no storage I/O during sampling.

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
are generated locally.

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
