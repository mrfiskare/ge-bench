# Measurement schema v1

UTF-8, LF or CRLF, tab-separated fields. Header: `ge-bench<TAB>1`. Empty lines
and lines beginning `#` are ignored. No quoting or escape sequences. Tabs/newlines
inside fields are forbidden. Unknown versions, row types, units and duplicate
metadata keys fail. Library: `src/lib.rs`; executable: `src/main.rs`.

```text
meta<TAB>key<TAB>value
event<TAB>name<TAB>timestamp<TAB>unit<TAB>clock<TAB>lane<TAB>frame_id
duration<TAB>name<TAB>value<TAB>unit<TAB>clock<TAB>lane<TAB>id_or_dash
aggregate<TAB>name<TAB>value<TAB>unit<TAB>clock<TAB>lane<TAB>id_or_dash
counter<TAB>name<TAB>value<TAB>unit<TAB>clock<TAB>lane<TAB>id_or_dash
```

`-` means missing, **not zero**. Numeric values are finite and nonnegative.
Event timestamps are mandatory exact integers <= 2^53. Supported units: `ns`,
`us`, `ms`, `s`, `cycles`, `count`, `bytes`, `fps`, `percent`. Clocks and lanes
are explicit identifiers. A duration in cycles is not automatically converted to
time, and GPU submission/wait is never renamed GPU execution.
Duration rows require time or cycles. A metric name/clock/lane cannot mix kinds
or units in one run: that would silently merge incompatible summary semantics.

## Required metadata

| Field | Meaning |
|---|---|
| build | Full 40- or 64-digit measured producer Git SHA, not ge-bench's SHA |
| variant | stock / upstream / fork / optimized |
| platform | host / vita / vita3k |
| firmware | Actual firmware, or `na` on a host |
| cpu_mhz, gpu_mhz, bus_mhz | Actual clock settings, numeric MHz; host may use `na` |
| clock_policy | fixed / uncontrolled / na |
| resolution | `960x544` for native events; describe actual producer configuration |
| settings | Stable, canonical settings string, including quality and timing switches |
| scene | Public scene identifier; include input content SHA-256 for real corpus work |
| warmup_ms, window_ms | Requested device windows; replay fills actual elapsed batch-window times |
| instrumentation | Feature and switch state, including GPU drain mode |
| source | Producer/adapter identity |
| synthetic | true / false: workload provenance, not whether the timing clock is real |
| host | Public host/device-class description, without hostname or serial number |
| boundary | capture-batch / display-setbuf / queue-accepted / another explicit observation boundary |

Other metadata is allowed and participates in compatibility checks. Keep private
paths, game dumps, serials, IP addresses and usernames out of metadata. Templates
are **examples**: replace their build and other conditions before real imports.

## Raw events and identity

Event names are `game`, `native`, `repeat`, `fallback`, `other`.

- `game`: completed/observed PSP game flip, with a unique frame ID.
  This is an observed flip call, not proof of game simulation progress.
- `native`: distinct secondary-renderer 960×544 frame at the stated boundary.
- `repeat`: presentation of the last native ID again, never native success.
- `fallback`: Sony's scaled picture, including CPU-drawn pictures. ID may be `-`.
- `other`: an explicitly unidentified event; never native success.

Timestamp order must strictly increase within each (clock, lane), regardless of
event name. Game/native IDs must be unique within their stream. Repeats must name
the last known native frame. The first native observation seeds the interval
stream; N distinct events provide N−1 intervals. Fallbacks and repeats extend the
gap to the next distinct native event; they do not produce native intervals.

PSP and ARM timestamps are **not synchronized**. Analyze local intervals only.
`unwrap_u32` permits an explicit single wrap only when a caller-supplied maximum
gap is below half the counter range; reset/backward/ambiguous data fail. The
NativeRes patch unwraps PSP time conservatively and flags implausible gaps. Frame
ID wrap, savestate loads and game changes require a new recording session.

## Statistical semantics

- Frametime: consecutive distinct native events, or consecutive game events,
  always labelled with clock, lane and boundary.
- Percentiles: nearest rank `sorted[ceil(p*N/100)-1]`.
- 1% low: `1000 / mean(slowest ceil(N/100) intervals in ms)`, at least one.
- Interval FPS: `1000 / mean(interval_ms)`. This is not a vblank count divided
  by an assumed refresh rate, and is not an endpoint-inclusive event count rate.
- Raw stages: mean/max over available observations, with observation counts.
- Aggregate/batch/label observations: mean/max of those observations only; never
  infer per-frame percentiles from an upstream average.
- Counters: **delta observations**, summed, not cumulative snapshots. Convert
  cumulative sources to deltas before emitting them.

Stages may nest and threads/processors overlap. No stage sum or fabricated
critical-path total exists. Find the bottleneck by examining end-to-end cadence,
waits, per-lane observations, and controlled follow-up measurements together.
Partial missing observations remain excluded with available observation counts;
inspect the raw records for missing coverage before making a claim.

## Comparison and summary

Comparisons reject metadata differences except build and variant, and require
matching metric/unit/clock/lane coverage. Physical device comparisons also require
fixed clocks. For process-isolated replay, actual elapsed warmup/window milliseconds
may differ **only when sample-batch metadata exists**: matching warmup batch count,
sample batch count, mode and runs per batch define equal work instead. All other
conditions still match. Descriptive uncontrolled-host comparisons are not claims
about handheld performance. Instrumentation on/off overhead runs deliberately have
different metadata: report each separately and calculate paired deltas; the normal
variant comparison must not silently waive that difference.

`summary` emits the same versioned grammar, preserving metadata and using only
aggregate rows with deterministic suffixes (`mean`, `max`, `p99`, etc.). Missing
stays `-`. It is an analysis output, not raw samples to analyze again. `report`
emits a compact Markdown table with absolute values, differences and percentages;
zero denominators have no percentage. A/B TSV summaries can be stored separately.
