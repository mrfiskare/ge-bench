# Requirements traceability and acceptance

This matrix covers the normative requirements in [initial-one-shot.md](../initial-one-shot.md)
and the final audit. Line ranges identify the text at `46891fd`; related clauses share
a row only when the implementation and verification are the same. Historical
context and proposed ecosystem targets are not silently promoted to delivered results.

**Verdict: complete in software, and measured on a physical Vita with generated scenes.**
Real games and physical display latency are not measured. Device results are separate
from the software evidence, under key V.

## Verification keys (commands actually executed)

All commands are from repository root unless stated; `$NATIVERES_ROOT` is the
disposable pinned clone, never the active fork. Full conditions/results: [verification](verification.md).

| Key | Command | Observed result |
|---|---|---|
| H | `cargo test --workspace --locked` | 41 tests pass (35 library integration, 6 CLI); zero failures |
| R | `cargo test --release --workspace --locked` | Same 41 pass |
| F | `cargo fmt --all -- --check`; optional rustfmt checks in verify-software.py | Pass |
| L | `cargo clippy --workspace --all-targets --locked -- -D warnings` | Pass |
| I | `cargo run -- patch-test target/audit-native all` | 12 process-isolated real-recorder scenarios pass |
| B | `python3 tools/verify-replay.py target/audit-native` | 24 workload/mode pairs × A/B; upstream six-scene CPU/raw regression passes |
| T | `python3 tools/verify-native.py target/audit-native` | PSP PRX and Vita ELF/SUPRX off/on built; zero unresolved ELF symbols; feature elimination verified |
| P | `PPSSPP_HEADLESS=... python3 frametests.py frametests/frametests.json --jobs 4` in disposable PPSSPP clone | 52/52; 0 failures/errors/new references |
| Q | Same upstream runner, `target/audit-corpus/verify.json --jobs 1` | Acquired lighting dump against PSP reference: 1/1; 0 new references |
| S | `python3 tools/verify-software.py --native target/audit-native --targets` | Consolidated JSON/logs; all 13 check groups pass |
| D | `python3 tools/test_bench.py` | 8 tests pass: a simulated Vita is restored after an interruption at any step; cleanup, comparison, locking, exit codes |
| V | `tools/bench.py` `live`, `overhead`, `gxm --on both` on one console | [Physical Vita](verification.md#physical-vita) |
| C | Fresh clone host checks + GitHub Actions | See final commit's Actions result and verification record |

## Original requirements

| Original lines / requirement | Actual location | Test / command and result | Status |
|---|---|---|---|
| 12–39: preserve dual rendering; reverify upstream facts | docs/sources.md, references.md; observation-only patch | T; pinned source/build inspection | Complete; hardware performance unclaimed |
| 41–64: identify read-only inputs; no unfinished dependency | Cargo.toml, docs/references.md | H without siblings/SDK; isolated clones; clean reference status | Complete |
| 66–78: focused, independent toolkit; inspect before designing | src/lib.rs, src/main.rs, docs/sources.md | H/B/T; no renderer or telemetry server added | Complete |
| 80–88: inspect game_fps/phase/cycles/calibration and activation | docs/sources.md source table and activation section | Actual pinned source inspection; label adapter H | Complete; absent public sampler explicitly identified |
| 90–97: replay modes/experiments, capture/render/log, existing regression | import_replay/import_log; main replay/regression | B; experiment overrides removed; upstream regression reused | Complete |
| 99–105: ge-gxm interface/runner, PPSSPP format/profiler | docs/sources.md; import_ge_gxm | Public f604b2d sources inspected; CASE/SUITE H; P/Q | Complete; no active ge-gxm dependency |
| 109–111: timing inventory, units/clocks/lanes/overlap | docs/sources.md | Clock-domain H; source references rechecked | Complete |
| 112–120: minimal versioned schema and all required metadata | docs/schema.md; Run::parse/validate | invalid_units_and_schema_rejected, metadata_mismatch_rejected H | Complete |
| 119–121: unit/domain separation; submit ≠ execution | Record, to_ms, import_log/import_live | clocks_and_lanes_not_combined; capture clock and timer tests H/I | Complete |
| 122–124: std-only library/CLI; real-format adapters | src/lib.rs/main.rs; Cargo.lock | all_adapters_through_cli_reject_bad_inputs_and_roundtrip_outputs H | Complete |
| 124–125: missing/zero, wrap, invalid timestamps, duplicate IDs, metadata | Run::validate, unwrap_u32, compatible | Named missing/wrap/timestamp/duplicate/metadata tests H | Complete |
| 126–128: statistics, no overlapping totals, compatible comparisons | stats/summarize/markdown/compatible | Hand-computed statistics, overlap and coverage tests H/R | Complete |
| 129–130: human and machine reports | markdown, summarize, Run::encode | Golden report + CLI summary H; B real replay reports | Complete |
| 131–138: reproducible protocol, scene/windows/clocks, metrics/overhead/checklist, optional emulator | docs/protocol.md; automatic finite session | I/T; offline consolidated job S; Vita3K compatibility inspected | Complete; physical runs V |
| 139–143: minimal optional patch, no fork modification | patches/nativeres-measure.patch + bench_measure.rs | T application/off/on/linkage; I actual recorder | Complete |
| 147–150: distinct native/game intervals, documented 1% low | stats/summarize; schema/report header | nearest_rank_and_hand_computed_low H | Complete |
| 152: nearest-rank percentiles | stats | 10- and 101-value hand calculations H | Complete |
| 153–154: 960×544 distinct native; fallback/repeat separate | validate, summarize; presented | fallback/repeat/mixed-rate H and I | Complete |
| 158: known percentile/low values | tests/measurements.rs | nearest_rank_and_hand_computed_low H | Complete |
| 159: missing ≠ zero | number, summarize, timer adapters | missing_is_not_zero; disabled timers H | Complete |
| 160: wrap/invalid/nonmonotonic timestamps | unwrap_u32, validate, recorder game | wrap/timestamp H; clock-error I | Complete |
| 161: duplicate IDs | validate | duplicate_frame_ids_rejected H | Complete |
| 162: fallback/native counting | presented, summarize | fallback_and_repeat_do_not_count_native H/I | Complete |
| 163: 20/30/60 versus 60 Hz | tests/measurements.rs | mixed_twenty_thirty_sixty_against_sixty_hz H | Complete |
| 164: reject incompatible metadata | compatible | metadata_mismatch_rejected; batch equality H | Complete |
| 165: overlapping stages not summed | summarize/markdown | overlapping_stages_are_never_summed H | Complete |
| 166: stable golden output | tests/fixtures/synthetic.md | golden_report H/R | Complete |
| 168–169: optional existing corpus runner; explicit absent skip | main regression | CLI absent/invalid/update guard H; B upstream CPU/raw | Complete |
| 173: defensible comparison from real supported input | replay command/import_replay/report | B: real upstream timing output, A/B reports | Complete |
| 174–175: tests; explicitly synthetic example; no fabricated stock | examples/synthetic.tsv; README | H/R golden synthetic report | Complete |
| 176–179: schema/contract/checklist; device optional; minimal deps | docs/schema/adapters/protocol; Cargo.toml | H independent; T target builds; V | Complete |
| 183–187: provide NativeRes/ge-gxm importers and producer contract, no runtime link | import_*; docs/adapters/optimization.md | Future-producer contract and ge-gxm tests H | Complete |
| 196–205: inspect/implement/fix/measure; reuse; no placeholders/framework expansion | Two Rust modules, existing replay/rings/scripts | H/I/B/T; actual report-index performance measurement | Complete |
| 206–213: upstream conventions/license, independent pinned path, explicit boundaries | patches + THIRD_PARTY.md + docs | T uses upstream scripts; no foreign runtime dependency | Complete |
| 217–223: reuse built-in deterministic tests/replay; no SDK for defaults | tests/, tools/patch_harness.rs | H/R; optional I/B; zero Cargo deps | Complete |
| 224–226: separate host/corpus/target/device; scoped features | verification groups, bench-measure gate | H/B/P/Q/T separate; no blanket all-features | Complete |
| 227–238: fmt/lint/toolchain/CI, actual counts, no silent fake greens | workflow, verify-software.py, verification.md | F/L/H/R/S/C; skipped/missing inputs explicitly reported | Complete |
| 239–240: host/emulator/device provenance | required platform/synthetic/boundary; docs | replay provenance H; I uses simulated-source label | Complete |
| 244–253: no Sony GE/render order/resource/sync changes; bounded work | observation-only NativeRes patches; bounded ring/FIFO | T identical PSP PRX off/on; I capacity/overflow/failure | Complete software boundary |
| 257–263: equivalent quality/settings/clocks/windows, no fake progress/drop claims | compatible, metadata, docs/protocol | H comparisons; B matching iteration counts; no ID-gap drop inference | Complete |
| 267–269: proposed whole-system 95%/90%/latency goals | docs/optimization.md | No stock/device claims | Targets explicitly deferred, not implementation requirements |
| 273–275: worst cases, absolute ms/bytes, overhead/throughput distinction | summarize max, markdown deltas; docs | H/B reports; overhead V | Complete |
| 279–285: before/after tests, baseline, real examples, scoped patches, read-only refs | verification.md; tests/fixtures/expected*.txt | Baseline 28 tests; final H/R; B; reference status clean | Complete |
| 286–294: noreply identity, privacy scan, explicit staging, verified public push | Git metadata and publication evidence | git var author/committer; authorized gh user/repo; diff review | Complete publication gate recorded with final commit |
| 295–298: no releases/tags/firmware; truthful deferred hardware | docs/protocol/verification.md | No release, tag or firmware change; device runs V | Complete |
| 302–310: GPL notices/attribution, unclear-license refs external, no private dumps | LICENSE, THIRD_PARTY.md, .gitignore | Only generated synthetic baselines committed; corpus in ignored target | Complete |
| 313–324: revisions, changed components, exact checks/counts, conditions and gaps | docs/verification.md + final report | Evidence table above; final remote/CI evidence | Complete |

## Audit-specific adversarial checks

| Concern | Production verification | Result |
|---|---|---|
| Duration printer changes units | replay_units_are_normalized_and_provenance_enforced | One ms metric; no split averages |
| Raw versus aggregate / mixed semantic names | validate, no-percentile tests, future producer test | Conflicting kinds/units rejected; batch percentiles absent |
| Sampling edges, PSP wrap, late/reordered/missing callbacks, buffer reuse | I real module at deterministic timestamps | Excluded warmup/end; pairing errors invalidate session |
| Queue/display failure and ring capacity/overflow | I failed/queue-full/overflow/capacity | Poisoned export rejected; 1,800 complete sampled frames fit |
| Partial writes, failed open/write, incomplete export | I + live_truncation_is_rejected | Complete end marker required; errors rejected |
| Invalid CLI, all adapters, unsupported versions | H CLI and measurement tests | Successful roundtrip plus invalid-input rejection |
| Future extension points | H producer roundtrip covering 16 metric categories | No dependency on nonexistent siblings |
| Performance-sensitive comparison | H wide_comparison... + before/after release CLI | 10,000 metrics retained; indexed lookup replaces quadratic scan |
| Fresh checkout / toolchain / lockfile / CI | C, host matrix stable and minimum Rust, native replay job | No hidden path/dependency; final outcome in verification record |

The original stock-baseline acceptance phrase does not authorize fabrication:
the stock numbers under V are measured, in one generated scene. GPU timestamps, input
latency and real games remain unmeasured.
