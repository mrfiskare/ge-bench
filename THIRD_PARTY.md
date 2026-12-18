# Attribution and data provenance

The project is GPL-3.0-or-later; new source files carry SPDX identifiers.

`tools/native_fixture.rs` adapts the synthetic `one_rectangle_dump` test from
NativeRes `core/src/bench.rs`, inspected at
`5c03e693327a610ec3e5d043643c4cb1ef32e53b`, GPL-3.0-or-later.
The original file has no individual copyright notice to preserve; its provenance
and modifications are recorded in the source header. It calls upstream's own
snapshot/dump writers and contains no game data. NativeRes project:
https://github.com/Divi-0/adrenaline-native-res

The generator now adds framebuffer/scissor setup, multiple lists, textures,
resource reuse/change and many-draw workloads. Committed expected hashes are
synthetic replay baselines, not PSP image or performance evidence.
`patches/vitasdk-linker-compat.patch` adapts NativeRes's GPL-3.0-or-later
`scripts/build-plugin.sh` and `scripts/hot-order.py` at the same revision to older
GNU ld's augmenting script syntax. No upstream notices were removed.

PPSSPP source was consulted for format/instrumentation behavior only; no PPSSPP
source was copied. PPSSPP-framedumps has no clear redistribution license and is
used only as an optional external input reference. No commercial dumps, screenshots,
firmware, saves, device logs or proprietary SDK material are included.

All committed TSV/test fixtures describe generated synthetic values. Measured
host smoke results in `docs/verification.md` come from executing upstream replay
on the generated rectangle, not from a game or handheld. Raw local artifacts stay
ignored. AI assistance disclosure remains in README.md.
