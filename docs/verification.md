# Verification record

## Revisions and toolchain

Implementation started from ge-bench `127b070011ad8619a85260731cc1fae162851a85`.
The implementation revision is the commit containing this record; use `git rev-parse
HEAD` rather than a self-referential embedded SHA.

| Input | Revision / status |
|---|---|
| NativeRes fork | `5c03e693327a610ec3e5d043643c4cb1ef32e53b`, clean read-only checkout |
| NativeRes reference/upstream | `8d19c9562686d58da42218077b401f1b6f23050e`, clean read-only checkout |
| PPSSPP | `de655576d26d54aa77f820d5640f9a13cd5d3197`, source inspection |
| PPSSPP-framedumps | Remote HEAD `e94a1c214cbda54ec8c9cb8d8a35734239760030`; local incomplete clone, no dumps/HEAD |
| ge-gxm | Not used, inspected for interfaces, linked, built or modified |

Host execution: Ubuntu under WSL2, x86_64; CPU clocks/governor uncontrolled and
not measured. Rust `1.101.0-nightly (21b707e3f 2026-09-30)`, Cargo
`1.101.0-nightly (f3865b2a4 2026-09-29)`, toolchain `nightly-2026-10-01`.
Git `2.47.1.windows.2`. rustfmt/clippy components were installed for that toolchain;
no toolchain default, reference source, global Git config or sibling was changed.
Package minimum Rust is 1.88; stable is the added CI configuration, not a locally
verified second toolchain.

Commands below use `NATIVERES_ROOT` for the inspected checkout and `GE_BENCH_ROOT`
for this checkout, deliberately excluding machine-specific absolute paths. Host
commands run at ge-bench root unless a different directory is stated.

## Automated and integration checks

| Status | Command | Actual result |
|---|---|---|
| PASS | `cargo fmt --all -- --check` | Owned Cargo package formatted |
| PASS | `cargo test --workspace --locked` | **28 passed**, 0 failed: 24 measurement tests + 4 CLI tests; 0 doc tests |
| PASS | `cargo clippy --workspace --all-targets --locked -- -D warnings` | No owned warnings |
| PASS | `rustfmt --edition 2021 --check patches/bench_measure.rs tools/native_fixture.rs` | Optional module/generator formatting |
| PASS | `rustfmt --edition 2021 --config skip_children=true --check tools/patch_harness.rs` | Harness formatting; module is copied into its temporary crate at execution |
| PASS | `git -C "$NATIVERES_ROOT" apply --check "$GE_BENCH_ROOT/patches/nativeres-measure.patch"` | Glue diff applies to pinned target; reference not modified |
| PASS | `cargo run -- patch-test "$NATIVERES_ROOT" all` | **5 scenarios passed**, actual module + upstream ring/formatter, simulated syscalls |
| PASS | `RUST_MIN_STACK=16777216 CARGO_TARGET_DIR="$GE_BENCH_ROOT/target/nativeres" cargo test --manifest-path "$NATIVERES_ROOT/Cargo.toml" -p nativeres-core --quiet` | **819 passed, 1 ignored**, 0 failed; 3 pre-existing unused-mut warnings |
| PASS | `CARGO_TARGET_DIR="$GE_BENCH_ROOT/target/nativeres" cargo build --release --manifest-path "$NATIVERES_ROOT/Cargo.toml" -p nativeres-replay` | Real NativeRes release executable built |
| PASS | `cargo run -- fixture "$NATIVERES_ROOT" target/rectangle.bin` | Upstream snapshot/dump writer generated a synthetic input |
| PASS | `ge-bench replay target/host-meta.tsv target/nativeres/release/replay target/rectangle.bin full 2 10 10000 target/run-a.tsv` | 10 sampled batches after 2 warmup batches |
| PASS | Same replay command with `target/run-b.tsv` output | Independent repeat, identical build/settings |
| PASS | `ge-bench report target/run-a.tsv target/run-b.tsv` | Real supported replay output imported and compared |
| PASS | `cargo run -- summary target/run-a.tsv` | Real measured input produces versioned machine-readable summary |
| PASS | `cargo run -- validate examples/device-meta.tsv` | Example metadata parses; values still must be replaced with actual run conditions |
| PASS (skip semantics) | CLI regression test with NATIVERES_TESTS unset | Explicit SKIP; no corpus validation claim |
| SKIP (upstream passes) | `RUST_MIN_STACK=16777216 CARGO_TARGET_DIR="$GE_BENCH_ROOT/target/nativeres" cargo test --release --manifest-path "$NATIVERES_ROOT/Cargo.toml" -p nativeres-replay --test regression -- --nocapture` | Upstream reports 1 passed **but explicitly says no frame dumps / nothing to replay**. Corpus unvalidated. |
| NOT RUN | PPSSPP framedump playback/corpus regression | No available checked-out corpus or built playback executable |
| NOT RUN | Vita/PSP target cross-build, feature on/off | No arm-vita-eabi compiler, Vita tools or Docker available in execution environment |
| NOT RUN | Vita3K smoke | No configured emulator/device session |
| NOT RUN | Physical Vita runs, clock calibration, overhead/latency | No attached physical Vita |

Public GitHub origin and the account's numeric noreply identity were verified.
Git credential-manager push dry-run succeeded even though the separate GitHub CLI
has no stored authentication. Scoped outgoing text was scanned for secrets,
private/personal paths, email addresses, private keys and machine identifiers;
no matches were found. Raw timing artifacts and generated dumps remain ignored.
`git diff --check` and clean read-only-reference status checks passed. No release,
tag, firmware installation or ge-gxm modification is part of this delivery.

The first NativeRes core invocation, outside its checkout, failed with a test
stack overflow because its local `.cargo/config.toml` was not picked up. The
documented explicit `RUST_MIN_STACK` rerun above passed. Initial formatting/clippy
issues were corrected before final checks; no failed check was relabelled success.
No pre-existing ge-bench automated tests existed at the scaffold revision.

## Real host execution on a synthetic workload

These are **measured host times on a synthetic single-rectangle input**, not game
performance, stock Adrenaline results, GPU execution, native presentation, or Vita
performance. No NativeRes optimization was made between A and B. Small differences
show repeat-run noise and upstream's rounded Duration output, not an improvement.

Conditions: NativeRes revision above, upstream release profile (`opt-level=2`, LTO),
instrument feature compiled in by replay, cycle masks/experiment disabled; fresh
process per batch; 2 discarded batches, 10 sample batches of 10,000 iterations each.
No rendering to a physical framebuffer occurs in this capture benchmark; 960×544
is the target configuration metadata. CPU/GPU/bus MHz and firmware are not applicable
or not measured on this host. Instrumentation overhead is **unmeasured**.

| Observation | A | B |
|---|---:|---:|
| Mean of 10 upstream batch means | 0.002150 ms (2.150 µs) | 0.002090 ms (2.090 µs) |
| Worst upstream batch mean | 0.003200 ms | 0.002200 ms |
| Actual warmup wall window | 79 ms | 69 ms |
| Actual sampling wall window including process startup | 363 ms | 353 ms |

Mean difference B−A: −0.000060 ms (−2.79%), **same-build noise**, not an optimization
claim. No p50/p95/p99 or 1% low is fabricated from these batch averages. Authorized
game-scene baselines and physical Vita metrics remain unavailable.

Generated input SHA-256 (`sha256sum target/rectangle.bin`):
`bb73d0ff40eb1a4b87d027194ee03d9e0fe1a0f1947b4c5d8bbcfae374500b36`.

## Remaining verification

Use the exact build/application steps in `patches/README.md` and the physical
hardware checklist in `docs/protocol.md`. Particularly verify callback serialization,
buffer/ID pairing and setbuf-to-visible-image correspondence, native/fallback
classification, export success, event-ring loss rejection, fixed clocks, ABBA
instrumentation overhead, worst scenes and genuine stock comparison. The host
patch harness cannot validate Vita ABI, imports, scheduling behavior or scanout.

Stage samples and calibration counters can be emitted through the documented
schema, but no public NativeRes liveprofile/livecycles command implementation was
found. Device profile activation beyond the finite patch requires a real development
extension; no fictional exporter or GPU timestamp interface is claimed.
