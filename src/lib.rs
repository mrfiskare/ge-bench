// SPDX-License-Identifier: GPL-3.0-or-later
//! Validated, explicit-clock measurement records. No renderer or target dependencies.
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write;

pub type Result<T> = std::result::Result<T, String>;
pub const REQUIRED: &[&str] = &[
    "build",
    "variant",
    "platform",
    "firmware",
    "cpu_mhz",
    "gpu_mhz",
    "bus_mhz",
    "resolution",
    "settings",
    "scene",
    "warmup_ms",
    "window_ms",
    "instrumentation",
    "source",
    "synthetic",
    "clock_policy",
    "host",
    "boundary",
];

#[derive(Clone, Debug, PartialEq)]
pub struct Record {
    pub kind: String,
    pub name: String,
    pub value: Option<f64>,
    pub unit: String,
    pub clock: String,
    pub lane: String,
    pub id: String,
}

impl Record {
    pub fn new(
        kind: &str,
        name: &str,
        value: Option<f64>,
        unit: &str,
        clock: &str,
        lane: &str,
        id: &str,
    ) -> Self {
        Self {
            kind: kind.into(),
            name: name.into(),
            value,
            unit: unit.into(),
            clock: clock.into(),
            lane: lane.into(),
            id: id.into(),
        }
    }
}

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Run {
    pub meta: BTreeMap<String, String>,
    pub records: Vec<Record>,
}

fn number(s: &str) -> Result<Option<f64>> {
    if s == "-" {
        return Ok(None);
    }
    let n: f64 = s.parse().map_err(|_| format!("invalid number: {s}"))?;
    if !n.is_finite() || n < 0.0 {
        return Err(format!("non-finite or negative value: {s}"));
    }
    Ok(Some(n))
}

impl Run {
    pub fn parse(text: &str) -> Result<Self> {
        let mut lines = text
            .lines()
            .filter(|l| !l.is_empty() && !l.starts_with('#'));
        if lines.next() != Some("ge-bench\t1") {
            return Err("expected ge-bench TSV version 1".into());
        }
        let mut run = Self::default();
        for line in lines {
            let f: Vec<_> = line.split('\t').collect();
            match f.as_slice() {
                ["meta", k, v] if !k.is_empty() && !v.is_empty() => {
                    if run.meta.insert(k.to_string(), v.to_string()).is_some() {
                        return Err(format!("duplicate metadata: {k}"));
                    }
                }
                [kind @ ("event" | "duration" | "aggregate" | "counter"), name, value, unit, clock, lane, id] =>
                {
                    run.records.push(Record::new(
                        kind,
                        name,
                        number(value)?,
                        unit,
                        clock,
                        lane,
                        id,
                    ));
                }
                _ => return Err(format!("invalid TSV row: {line}")),
            }
        }
        run.validate()?;
        Ok(run)
    }

    pub fn validate(&self) -> Result<()> {
        for k in REQUIRED {
            if !self.meta.contains_key(*k) {
                return Err(format!("missing metadata: {k}"));
            }
        }
        for (k, v) in &self.meta {
            if k.is_empty()
                || v.is_empty()
                || k.contains(['\t', '\n', '\r'])
                || v.contains(['\t', '\n', '\r'])
            {
                return Err("invalid metadata text".into());
            }
        }
        let build = &self.meta["build"];
        if !matches!(build.len(), 40 | 64) || !build.bytes().all(|c| c.is_ascii_hexdigit()) {
            return Err("build must be a full Git SHA".into());
        }
        if !matches!(
            self.meta["variant"].as_str(),
            "stock" | "upstream" | "fork" | "optimized"
        ) {
            return Err("invalid variant".into());
        }
        if !matches!(self.meta["platform"].as_str(), "host" | "vita" | "vita3k") {
            return Err("invalid platform".into());
        }
        if self.meta["platform"] == "vita" && self.meta["firmware"] == "na" {
            return Err("Vita requires firmware metadata".into());
        }
        if self
            .meta
            .get("gpu_measure")
            .is_some_and(|s| !matches!(s.as_str(), "off" | "1" | "2"))
        {
            return Err("gpu_measure must be off, 1, or 2".into());
        }
        if !matches!(self.meta["synthetic"].as_str(), "true" | "false") {
            return Err("synthetic must be true or false".into());
        }
        if !matches!(
            self.meta["clock_policy"].as_str(),
            "fixed" | "uncontrolled" | "na"
        ) {
            return Err("invalid clock_policy".into());
        }
        for k in ["warmup_ms", "window_ms"] {
            if number(&self.meta[k])?.is_none() {
                return Err(format!("{k} must be numeric"));
            }
        }
        for k in ["cpu_mhz", "gpu_mhz", "bus_mhz"] {
            if self.meta[k] != "na" && number(&self.meta[k])?.is_none_or(|v| v == 0.0) {
                return Err(format!("invalid {k}"));
            }
            if self.meta["platform"] == "vita" && self.meta[k] == "na" {
                return Err(format!("Vita requires {k}"));
            }
        }
        let mut times = BTreeMap::new();
        let mut ids = BTreeSet::new();
        let mut last_native: BTreeMap<(&str, &str), &str> = BTreeMap::new();
        for r in &self.records {
            if !matches!(
                r.kind.as_str(),
                "event" | "duration" | "aggregate" | "counter"
            ) {
                return Err("invalid record kind".into());
            }
            for s in [&r.name, &r.unit, &r.clock, &r.lane, &r.id] {
                if s.is_empty() || s.contains(['\t', '\n', '\r']) {
                    return Err("invalid record text".into());
                }
            }
            if r.value.is_some_and(|v| !v.is_finite() || v < 0.0) {
                return Err("invalid numeric value".into());
            }
            if !matches!(
                r.unit.as_str(),
                "ns" | "us" | "ms" | "s" | "cycles" | "count" | "bytes" | "fps" | "percent"
            ) {
                return Err(format!("unknown unit: {}", r.unit));
            }
            if r.kind == "event" {
                if !matches!(
                    r.name.as_str(),
                    "game" | "native" | "repeat" | "fallback" | "other"
                ) {
                    return Err("invalid event name".into());
                }
                if !matches!(r.unit.as_str(), "ns" | "us" | "ms" | "s") {
                    return Err("events need time units".into());
                }
                let t = r.value.ok_or("event timestamp missing")?;
                if t.fract() != 0.0 || t > (1u64 << 53) as f64 {
                    return Err("event timestamps must be exact integers <= 2^53".into());
                }
                let key = (&r.clock, &r.lane);
                let ms = to_ms(t, &r.unit).ok_or("invalid event time")?;
                if times.insert(key, ms).is_some_and(|old| ms <= old) {
                    return Err(
                        "non-monotonic/wrapped timestamp: unwrap explicitly before import".into(),
                    );
                }
                if matches!(r.name.as_str(), "native" | "game")
                    && (r.id == "-" || !ids.insert((&r.name, &r.clock, &r.lane, &r.id)))
                {
                    return Err("missing/duplicate frame ID".into());
                }
                if r.name == "native" {
                    if self.meta["resolution"] != "960x544" {
                        return Err("native events require 960x544".into());
                    }
                    last_native.insert((&r.clock, &r.lane), &r.id);
                } else if r.name == "repeat"
                    && last_native.get(&(&r.clock, &r.lane)) != Some(&r.id.as_str())
                {
                    return Err("repeat must reference the last native frame in its lane".into());
                }
            }
        }
        Ok(())
    }

    pub fn encode(&self) -> String {
        let mut out = "ge-bench\t1\n".to_string();
        for (k, v) in &self.meta {
            writeln!(out, "meta\t{k}\t{v}").unwrap();
        }
        for r in &self.records {
            let v = r.value.map_or("-".into(), |v| v.to_string());
            writeln!(
                out,
                "{}\t{}\t{v}\t{}\t{}\t{}\t{}",
                r.kind, r.name, r.unit, r.clock, r.lane, r.id
            )
            .unwrap();
        }
        out
    }
}

pub fn to_ms(v: f64, unit: &str) -> Option<f64> {
    match unit {
        "ns" => Some(v / 1e6),
        "us" => Some(v / 1e3),
        "ms" => Some(v),
        "s" => Some(v * 1e3),
        _ => None,
    }
}

/// A wrapped 32-bit clock is accepted only with a caller-provided maximum gap < half its range.
pub fn unwrap_u32(previous: u32, current: u32, max_gap: u32) -> Result<u64> {
    let gap = current.wrapping_sub(previous);
    if max_gap >= 1 << 31 || gap == 0 || gap > max_gap {
        return Err("ambiguous wrap/reset/non-monotonic clock".into());
    }
    Ok(gap as u64)
}

#[derive(Debug, PartialEq)]
pub struct Stats {
    pub n: usize,
    pub mean: f64,
    pub p50: f64,
    pub p95: f64,
    pub p99: f64,
    pub low: f64,
}

pub fn stats(values: &[f64]) -> Result<Stats> {
    if values.is_empty() || values.iter().any(|v| !v.is_finite() || *v <= 0.0) {
        return Err("frametimes must be finite and positive".into());
    }
    let mut v = values.to_vec();
    v.sort_by(f64::total_cmp);
    let n = v.len();
    let rank = |p: usize| v[(n * p).div_ceil(100) - 1];
    let worst = n.div_ceil(100);
    let slow = v[n - worst..].iter().map(|x| x / worst as f64).sum::<f64>();
    Ok(Stats {
        n,
        mean: v.iter().map(|x| x / n as f64).sum::<f64>(),
        p50: rank(50),
        p95: rank(95),
        p99: rank(99),
        low: 1000.0 / slow,
    })
}

pub fn compatible(a: &Run, b: &Run) -> Result<()> {
    a.validate()?;
    b.validate()?;
    if a.meta["platform"] == "vita"
        && a.meta["synthetic"] == "false"
        && a.meta["clock_policy"] != "fixed"
    {
        return Err("device comparisons require fixed clocks".into());
    }
    let keys: BTreeSet<_> = a.meta.keys().chain(b.meta.keys()).collect();
    for k in keys {
        let batch_wall_time = a.meta.get("boundary").is_some_and(|x| x == "capture-batch")
            && a.meta.contains_key("sample_batches")
            && b.meta.contains_key("sample_batches")
            && matches!(k.as_str(), "warmup_ms" | "window_ms");
        if !matches!(k.as_str(), "build" | "variant")
            && !batch_wall_time
            && a.meta.get(k) != b.meta.get(k)
        {
            return Err(format!("incompatible metadata: {k}"));
        }
    }
    let signature = |r: &Run| {
        r.records
            .iter()
            .map(|x| (&x.kind, &x.name, &x.unit, &x.clock, &x.lane))
            .map(|x| format!("{x:?}"))
            .collect::<BTreeSet<_>>()
    };
    let sa = signature(a);
    let sb = signature(b);
    if sa != sb {
        return Err("incompatible measurement coverage".into());
    }
    Ok(())
}

/// Summary uses the same TSV grammar; all summary values are aggregates, never raw samples.
pub fn summarize(run: &Run) -> Result<Run> {
    run.validate()?;
    let mut out = Run {
        meta: run.meta.clone(),
        records: vec![],
    };
    let mut groups: BTreeMap<(String, String, String, String, String), Vec<f64>> = BTreeMap::new();
    let mut previous = BTreeMap::new();
    for r in &run.records {
        if r.kind == "event" {
            let v = to_ms(r.value.unwrap(), &r.unit).unwrap();
            if matches!(r.name.as_str(), "game" | "native") {
                if let Some(old) = previous.insert((&r.name, &r.clock, &r.lane), v) {
                    groups
                        .entry((
                            "cadence".into(),
                            r.name.clone(),
                            "ms".into(),
                            r.clock.clone(),
                            r.lane.clone(),
                        ))
                        .or_default()
                        .push(v - old);
                }
            }
            let key = (
                "count".into(),
                r.name.clone(),
                "count".into(),
                r.clock.clone(),
                r.lane.clone(),
            );
            groups.entry(key).or_default().push(1.0);
        } else {
            let key = (
                r.kind.clone(),
                r.name.clone(),
                r.unit.clone(),
                r.clock.clone(),
                r.lane.clone(),
            );
            let values = groups.entry(key).or_default();
            if let Some(v) = r.value {
                values.push(v);
            }
        }
    }
    for ((kind, name, unit, clock, lane), values) in groups {
        let mut emit = |suffix: &str, value: Option<f64>, u: &str| {
            out.records.push(Record::new(
                "aggregate",
                &format!("{name}.{suffix}"),
                value,
                u,
                &clock,
                &lane,
                "-",
            ))
        };
        if kind == "count" || kind == "counter" {
            emit(
                "total",
                (!values.is_empty()).then(|| values.iter().sum()),
                &unit,
            );
        } else if kind == "cadence" {
            let s = stats(&values)?;
            emit("intervals", Some(s.n as f64), "count");
            for (suffix, v) in [
                ("mean", s.mean),
                ("p50", s.p50),
                ("p95", s.p95),
                ("p99", s.p99),
            ] {
                emit(suffix, Some(v), "ms");
            }
            emit("one_percent_low", Some(s.low), "fps");
            emit("interval_fps", Some(1000.0 / s.mean), "fps");
        } else {
            emit("observations", Some(values.len() as f64), "count");
            emit(
                "mean",
                (!values.is_empty()).then(|| values.iter().sum::<f64>() / values.len() as f64),
                &unit,
            );
            emit("max", values.iter().copied().max_by(f64::total_cmp), &unit);
        }
    }
    out.validate()?;
    Ok(out)
}

fn cell(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('|', "&#124;")
}
fn val(v: Option<f64>) -> String {
    v.map_or("missing".into(), |v| format!("{v:.3}"))
}

pub fn markdown(a: &Run, b: Option<&Run>) -> Result<String> {
    if let Some(b) = b {
        compatible(a, b)?;
    }
    let sa = summarize(a)?;
    let sb = b.map(summarize).transpose()?;
    let mut out = String::from("# ge-bench report\n\nPercentiles: nearest rank. 1% low: 1000 / mean of slowest ceil(N/100) intervals in ms (at least one).\nCadence is between distinct events, not vblank counts. Stages may overlap or nest: never summed.\nAggregate/batch timings have no frametime percentiles. GPU submit/wait is not GPU execution.\n\n");
    if a.meta["synthetic"] == "true" {
        out.push_str("**SYNTHETIC — not benchmark evidence.**\n\n");
    }
    writeln!(out, "Platform: **{}**. Boundary: **{}**. Physical Vita performance: **unverified by this report**.\n", cell(&a.meta["platform"]), cell(&a.meta["boundary"])).unwrap();
    out.push_str("| Metadata | A | B |\n|---|---|---|\n");
    for (k, v) in &a.meta {
        writeln!(
            out,
            "| {} | {} | {} |",
            cell(k),
            cell(v),
            b.map_or("—".into(), |b| cell(&b.meta[k]))
        )
        .unwrap();
    }
    out.push_str("\n| Metric | Unit | Clock / lane | A | B | B − A | Change |\n|---|---|---|---:|---:|---:|---:|\n");
    for r in &sa.records {
        let other = sb
            .as_ref()
            .and_then(|b| {
                b.records.iter().find(|x| {
                    x.name == r.name && x.unit == r.unit && x.clock == r.clock && x.lane == r.lane
                })
            })
            .and_then(|r| r.value);
        let delta = r.value.zip(other).map(|(a, b)| b - a);
        let pct = r
            .value
            .zip(delta)
            .filter(|(a, _)| *a != 0.0)
            .map(|(a, d)| 100.0 * d / a);
        writeln!(
            out,
            "| {} | {} | {} / {} | {} | {} | {} | {} |",
            cell(&r.name),
            r.unit,
            cell(&r.clock),
            cell(&r.lane),
            val(r.value),
            val(other),
            val(delta),
            pct.map_or("—".into(), |v| format!("{v:+.2}%"))
        )
        .unwrap();
    }
    out.push_str("\nMissing is not zero. Instrumentation overhead and physical display latency require paired device runs.\n");
    Ok(out)
}

/// Parse actual NativeRes Duration debug formatting (including the micro sign).
pub fn duration(s: &str) -> Result<(f64, &'static str)> {
    for (suffix, unit) in [
        ("ns", "ns"),
        ("µs", "us"),
        ("μs", "us"),
        ("us", "us"),
        ("ms", "ms"),
        ("s", "s"),
    ] {
        if let Some(n) = s.strip_suffix(suffix) {
            return Ok((number(n)?.ok_or("missing duration")?, unit));
        }
    }
    Err(format!("duration lacks supported unit: {s}"))
}

pub fn import_replay(run: &mut Run, text: &str) -> Result<usize> {
    let before = run.records.len();
    for l in text.lines() {
        let Some((mode, rest)) = l.trim().split_once(':') else {
            continue;
        };
        if !matches!(mode, "walk" | "stats" | "produce" | "full") {
            continue;
        }
        let (timing, tail) = rest
            .trim()
            .split_once(" per frame, ")
            .ok_or("malformed replay timing")?;
        let (v, unit) = duration(timing.trim())?;
        let runs = tail
            .rsplit_once('(')
            .and_then(|(_, s)| s.strip_suffix(" runs)"))
            .ok_or("missing replay runs")?;
        if runs.parse::<u64>().map_err(|_| "invalid replay runs")? == 0 {
            return Err("zero replay runs".into());
        }
        if run.meta.get("batch_runs").is_some_and(|x| x != runs) {
            return Err("mixed replay batch sizes".into());
        }
        run.meta.insert("batch_runs".into(), runs.into());
        run.records.push(Record::new(
            "aggregate",
            &format!("capture.{mode}.batch_mean"),
            Some(v),
            unit,
            "host-instant",
            "replay",
            "-",
        ));
    }
    if run.records.len() == before {
        return Err("no NativeRes replay timings found".into());
    }
    Ok(run.records.len() - before)
}

/// Import selected real key=value fields, retaining upstream aggregation and units.
pub fn import_log(run: &mut Run, text: &str, render: bool) -> Result<usize> {
    let before = run.records.len();
    for line in text.lines() {
        let recognized = if render {
            line.split_whitespace().any(|x| x.starts_with("frames="))
        } else {
            line.starts_with("frame=")
        };
        if !recognized {
            continue;
        }
        for token in line.split_whitespace() {
            let Some((key, value)) = token.split_once('=') else {
                continue;
            };
            let timing = if render {
                matches!(
                    key,
                    "avg_total"
                        | "avg_textures"
                        | "avg_decode"
                        | "begin"
                        | "loop"
                        | "convert"
                        | "indices"
                        | "end"
                        | "gpu"
                )
            } else {
                matches!(key, "cpu" | "run")
            };
            if timing {
                let (v, unit) = duration(value)?;
                // gpu=0 is emitted when timing is disabled; it is not evidence of zero GPU work.
                let measured = !(render
                    && key == "gpu"
                    && run.meta.get("gpu_measure").is_none_or(|s| s == "off"));
                let name = if key == "gpu" {
                    "render.finish_wait".into()
                } else {
                    format!("{}.{}", if render { "render" } else { "capture" }, key)
                };
                run.records.push(Record::new(
                    if render { "aggregate" } else { "duration" },
                    &name,
                    measured.then_some(v),
                    unit,
                    "vita-process",
                    if render { "display" } else { "capture" },
                    "-",
                ));
            } else if render && matches!(key, "hashed_kb_per_frame" | "texture_kb" | "arena_kb") {
                run.records.push(Record::new(
                    "aggregate",
                    &format!("render.{key}.bytes"),
                    number(value)?.map(|v| v * 1024.0),
                    "bytes",
                    "vita-process",
                    "display",
                    "-",
                ));
            } else if render
                && matches!(
                    key,
                    "frames" | "fallback_frames" | "cpu_frames" | "moved_on_frames"
                )
            {
                run.records.push(Record::new(
                    "counter",
                    &format!("render.{key}"),
                    number(value)?,
                    "count",
                    "vita-process",
                    "display",
                    "-",
                ));
            } else if !render && matches!(key, "draws" | "verts" | "cmds" | "dropped") {
                run.records.push(Record::new(
                    "counter",
                    &format!("capture.{key}"),
                    number(value)?,
                    "count",
                    "vita-process",
                    "capture",
                    "-",
                ));
            }
        }
    }
    if before == run.records.len() {
        return Err("no supported NativeRes log fields found".into());
    }
    Ok(run.records.len() - before)
}

/// Optional patch output: gb1 EVENT TIMESTAMP_US FRAME_ID; lanes have independent clocks.
pub fn import_live(run: &mut Run, text: &str) -> Result<usize> {
    if run
        .meta
        .get("boundary")
        .is_none_or(|s| s != "display-setbuf")
    {
        return Err("gb1 requires boundary=display-setbuf".into());
    }
    let before = run.records.len();
    let mut ended = false;
    for line in text.lines().filter(|l| l.starts_with("gb1\t")) {
        let f: Vec<_> = line.split('\t').collect();
        if f.len() != 4 {
            return Err("malformed gb1 record".into());
        }
        if ended {
            return Err("gb1 data after end marker".into());
        }
        if f[1] == "end" && f[2] == "0" && f[3] == "0" {
            ended = true;
            continue;
        }
        if f[1] == "queue_latency" {
            run.records.push(Record::new(
                "duration",
                "queue_to_setbuf",
                number(f[2])?,
                "us",
                "vita-process",
                "display-setbuf",
                f[3],
            ));
            continue;
        }
        let display_lane = "display-setbuf";
        let (name, clock, lane) = match f[1] {
            "game" => ("game", "psp-system", "game"),
            "native" => ("native", "vita-process", display_lane),
            "repeat" => ("repeat", "vita-process", display_lane),
            "fallback" => ("fallback", "vita-process", display_lane),
            _ => return Err("unknown gb1 event".into()),
        };
        run.records.push(Record::new(
            "event",
            name,
            number(f[2])?,
            "us",
            clock,
            lane,
            f[3],
        ));
    }
    if before == run.records.len() || !ended {
        return Err("no complete gb1 session (missing measurements/end marker)".into());
    }
    Ok(run.records.len() - before)
}

/// Upstream label transcription: aggregates with quantization, never raw samples.
pub fn import_diagnostics(run: &mut Run, text: &str) -> Result<usize> {
    let before = run.records.len();
    for line in text.lines() {
        let fields: Vec<_> = line.split_whitespace().collect();
        let names = match fields.first().copied() {
            Some("GAME") => [
                ("GAME", "game_fps", "fps"),
                ("DRAWN", "drawn_fps", "fps"),
                ("LOW", "legacy_low", "fps"),
            ],
            Some("HELD") => [
                ("HELD", "held", "count"),
                ("SKIP", "skipped", "count"),
                ("GAP", "gap", "ms"),
            ],
            Some("CPU") => [
                ("CPU", "cpu_mean", "ms"),
                ("MAX", "cpu_max", "ms"),
                ("SWAP", "swap_max", "ms"),
            ],
            _ => continue,
        };
        if fields.len() != 6 {
            return Err("malformed diagnostics line".into());
        }
        for (pair, (expected, name, unit)) in fields.as_chunks::<2>().0.iter().zip(names) {
            if pair[0] != expected {
                return Err("malformed diagnostics labels".into());
            }
            run.records.push(Record::new(
                "aggregate",
                &format!("label.{name}"),
                number(pair[1])?,
                unit,
                "vita-process",
                "display-label",
                "-",
            ));
        }
    }
    if before == run.records.len() {
        return Err("no NativeRes diagnostics found".into());
    }
    Ok(run.records.len() - before)
}
