# ge-bench report

Percentiles: nearest rank. 1% low: 1000 / mean of slowest ceil(N/100) intervals in ms (at least one).
Cadence is between distinct events, not vblank counts. Stages may overlap or nest: never summed.
Aggregate/batch timings have no frametime percentiles. GPU submit/wait is not GPU execution.

**SYNTHETIC — not benchmark evidence.**

Platform: **host**. Boundary: **queue-accepted**. Physical Vita performance: **unverified by this report**.

| Metadata | A | B |
|---|---|---|
| boundary | queue-accepted | — |
| build | 127b070011ad8619a85260731cc1fae162851a85 | — |
| bus_mhz | na | — |
| clock_policy | na | — |
| cpu_mhz | na | — |
| firmware | na | — |
| gpu_mhz | na | — |
| host | synthetic | — |
| instrumentation | synthetic | — |
| platform | host | — |
| resolution | 960x544 | — |
| scene | generated-cadence | — |
| settings | synthetic-only | — |
| source | generated | — |
| synthetic | true | — |
| variant | fork | — |
| warmup_ms | 0 | — |
| window_ms | 100 | — |

| Metric | Unit | Clock / lane | A | B | B − A | Change |
|---|---|---|---:|---:|---:|---:|
| native.intervals | count | vita-process / display-queue | 2.000 | missing | missing | — |
| native.mean | ms | vita-process / display-queue | 33.334 | missing | missing | — |
| native.p50 | ms | vita-process / display-queue | 16.667 | missing | missing | — |
| native.p95 | ms | vita-process / display-queue | 50.001 | missing | missing | — |
| native.p99 | ms | vita-process / display-queue | 50.001 | missing | missing | — |
| native.one_percent_low | fps | vita-process / display-queue | 20.000 | missing | missing | — |
| native.interval_fps | fps | vita-process / display-queue | 29.999 | missing | missing | — |
| fallback.total | count | vita-process / display-queue | 1.000 | missing | missing | — |
| native.total | count | vita-process / display-queue | 3.000 | missing | missing | — |
| repeat.total | count | vita-process / display-queue | 1.000 | missing | missing | — |

Missing is not zero. Instrumentation overhead and physical display latency require paired device runs.
