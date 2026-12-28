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
        if self
            .meta
            .get("drawtiming")
            .is_some_and(|v| !matches!(v.as_str(), "on" | "off"))
        {
            return Err("drawtiming must be on or off".into());
        }
        let mut times = BTreeMap::new();
        let mut metrics = BTreeMap::new();
        let mut ids = BTreeSet::new();
        let mut last_native: BTreeMap<(&str, &str), &str> = BTreeMap::new();
        for r in &self.records {
            if r.kind != "event" {
                let key = (&r.name, &r.clock, &r.lane);
                if metrics
                    .insert(key, (&r.kind, &r.unit))
                    .is_some_and(|old| old != (&r.kind, &r.unit))
                {
                    return Err("mixed kinds or units for one metric".into());
                }
            }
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
            if r.kind == "duration"
                && !matches!(r.unit.as_str(), "ns" | "us" | "ms" | "s" | "cycles")
            {
                return Err("duration needs time or cycle units".into());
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
        // `package` is the hash of the measured artifact: it changes with every build.
        if !matches!(k.as_str(), "build" | "variant" | "package")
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

/// Two recordings of one build differ by a few microseconds, which is a lot for a tiny stage in percent.
pub const NEGLIGIBLE_MS: f64 = 0.05;

/// Whether a larger value of this summary metric is worse (`Some(true)`), better, or not judged.
fn larger_is_worse(r: &Record) -> Option<bool> {
    let suffix = r.name.rsplit('.').next().unwrap_or("");
    match (suffix, r.unit.as_str()) {
        ("one_percent_low" | "interval_fps", "fps") => Some(false),
        ("mean" | "p95" | "p99", unit) if to_ms(1.0, unit).is_some() => Some(true),
        ("total", _) if r.name == "fallback.total" => Some(true),
        _ => None,
    }
}

/// Metrics of `b` that are worse than in `a` by more than `percent`, and how many were judged.
/// Single worst observations, sample counts and stage sums are not judged, and neither are changes
/// of a time by less than [`NEGLIGIBLE_MS`].
pub fn regressions(a: &Run, b: &Run, percent: f64) -> Result<(usize, Vec<String>)> {
    if !percent.is_finite() || percent < 0.0 {
        return Err("the allowed regression must be a percentage of zero or more".into());
    }
    compatible(a, b)?;
    let (sa, sb) = (summarize(a)?, summarize(b)?);
    let after: BTreeMap<_, _> = sb
        .records
        .iter()
        .map(|r| ((&r.name, &r.unit, &r.clock, &r.lane), r.value))
        .collect();
    let mut judged = 0;
    let mut worse = Vec::new();
    for r in &sa.records {
        let Some(up_is_worse) = larger_is_worse(r) else {
            continue;
        };
        let other = after
            .get(&(&r.name, &r.unit, &r.clock, &r.lane))
            .copied()
            .flatten();
        let (Some(old), Some(new)) = (r.value, other) else {
            if r.value != other {
                worse.push(format!("{}: measured in only one run", r.name));
            }
            continue;
        };
        judged += 1;
        let loss = if up_is_worse { new - old } else { old - new };
        let negligible = to_ms(loss, &r.unit).is_some_and(|ms| ms < NEGLIGIBLE_MS);
        if loss > old * percent / 100.0 && !negligible {
            let change = if old == 0.0 {
                "was zero".into()
            } else {
                format!("{:+.2}%", 100.0 * (new - old) / old)
            };
            worse.push(format!(
                "{}: {old:.3} -> {new:.3} {} ({change})",
                r.name, r.unit
            ));
        }
    }
    if judged == 0 {
        return Err("the runs have no metric that can be judged".into());
    }
    Ok((judged, worse))
}

/// Checks that two platforms completed the same ge-gxm cases at the same resolution.
/// Returns the number of cases. Their timings are deliberately not compared.
pub fn parity(a: &Run, b: &Run) -> Result<usize> {
    a.validate()?;
    b.validate()?;
    if a.meta["platform"] == b.meta["platform"] {
        return Err("parity needs runs from two different platforms".into());
    }
    for key in ["build", "package", "resolution", "boundary"] {
        if a.meta.get(key) != b.meta.get(key) {
            return Err(format!("parity needs the same {key}"));
        }
    }
    let cases = |r: &Run| -> BTreeMap<String, String> {
        r.meta
            .iter()
            .filter(|(k, _)| k.starts_with("ge_gxm.case_"))
            .map(|(k, v)| (k.clone(), v.clone()))
            .collect()
    };
    let (ca, cb) = (cases(a), cases(b));
    if ca.is_empty() || ca != cb {
        return Err("the runs did not complete the same ge-gxm cases".into());
    }
    Ok(ca.len())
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
    let other_metrics: BTreeMap<_, _> = sb
        .as_ref()
        .into_iter()
        .flat_map(|r| &r.records)
        .map(|r| ((&r.name, &r.unit, &r.clock, &r.lane), r.value))
        .collect();
    let mut out = String::from("# ge-bench report\n\nPercentiles: nearest rank. 1% low: 1000 / mean of slowest ceil(N/100) intervals in ms (at least one).\nCadence is between distinct events, not vblank counts. Stages may overlap or nest: never summed.\nAggregate/batch timings have no frametime percentiles. GPU submit/wait is not GPU execution.\n\n");
    let vita = a.meta["platform"] == "vita";
    if a.meta["synthetic"] == "true" && vita {
        out.push_str(
            "**GENERATED WORKLOAD — real device timings, but not evidence about games.**\n\n",
        );
    } else if a.meta["synthetic"] == "true" {
        out.push_str("**SYNTHETIC — not benchmark evidence.**\n\n");
    }
    let evidence = if vita {
        "Measured on a physical Vita under the conditions below, and only at this boundary."
    } else {
        "Physical Vita performance: **unverified by this report**."
    };
    writeln!(
        out,
        "Platform: **{}**. Boundary: **{}**. {evidence}\n",
        cell(&a.meta["platform"]),
        cell(&a.meta["boundary"])
    )
    .unwrap();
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
        let other = other_metrics
            .get(&(&r.name, &r.unit, &r.clock, &r.lane))
            .copied()
            .flatten();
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
    if run.meta.get("platform").is_none_or(|v| v != "host")
        || run
            .meta
            .get("boundary")
            .is_none_or(|v| v != "capture-batch")
    {
        return Err("replay requires host/capture-batch metadata".into());
    }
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
            Some(to_ms(v, unit).unwrap()),
            "ms",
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
        let empty_window = render && line.split_whitespace().any(|token| token == "frames=0");
        if !render {
            for token in line.split_whitespace() {
                let Some((key, value)) = token.split_once('=') else {
                    continue;
                };
                let fields: Vec<_> = value.split('/').collect();
                let mut emit = |name: &str,
                                value: &str,
                                suffix: &str,
                                kind: &str,
                                unit: &str,
                                lane: &str,
                                scale: f64|
                 -> Result<()> {
                    let value = value
                        .strip_suffix(suffix)
                        .ok_or("malformed compound capture field")?;
                    run.records.push(Record::new(
                        kind,
                        name,
                        number(value)?.map(|v| v * scale),
                        unit,
                        "vita-process",
                        lane,
                        "-",
                    ));
                    Ok(())
                };
                match key {
                    "walk" => {
                        if fields.len() != 3 {
                            return Err("malformed walk field".into());
                        }
                        for (name, value, suffix) in [
                            ("capture.walk", fields[0], ""),
                            ("capture.copies_wait", fields[1], ""),
                            ("capture.walk_stream_wait", fields[2], "ms"),
                        ] {
                            emit(name, value, suffix, "duration", "ms", "capture", 1.)?;
                        }
                    }
                    "copy" => {
                        if fields.len() != 4 {
                            return Err("malformed copy field".into());
                        }
                        emit(
                            "capture.copy",
                            fields[0],
                            "us",
                            "duration",
                            "us",
                            "capture",
                            1.,
                        )?;
                        emit(
                            "capture.copy_calls",
                            fields[1],
                            "x",
                            "counter",
                            "count",
                            "capture",
                            1.,
                        )?;
                        emit(
                            "capture.direct_copies",
                            fields[2],
                            "direct",
                            "counter",
                            "count",
                            "capture",
                            1.,
                        )?;
                        emit(
                            "capture.direct_bytes",
                            fields[3],
                            "k",
                            "counter",
                            "bytes",
                            "capture",
                            1024.,
                        )?;
                    }
                    "stream" => {
                        if fields.len() != 2 {
                            return Err("malformed stream field".into());
                        }
                        emit(
                            "capture.stream_wait",
                            fields[0],
                            "waited",
                            "duration",
                            "us",
                            "capture",
                            1.,
                        )?;
                        emit(
                            "recorder.busy",
                            fields[1],
                            "busy",
                            "duration",
                            "us",
                            "recorder",
                            1.,
                        )?;
                    }
                    "free" | "ours" => emit(
                        &format!("memory.{key}"),
                        value,
                        "k",
                        "aggregate",
                        "bytes",
                        "capture",
                        1024.,
                    )?,
                    _ => (),
                }
            }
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
                        | "lookup"
                        | "tex_begin"
                        | "tex_hash"
                        | "palette"
                        | "avg_refresh"
                )
            } else {
                matches!(key, "cpu" | "run")
            };
            if timing {
                let (v, unit) = duration(value)?;
                // gpu=0 is emitted when timing is disabled; it is not evidence of zero GPU work.
                let measured = !empty_window
                    && !(render
                        && ((key == "gpu"
                            && run.meta.get("gpu_measure").is_none_or(|s| s == "off"))
                            || (matches!(key, "convert" | "indices")
                                && run.meta.get("drawtiming").is_none_or(|s| s != "on"))));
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
                    if !render && key == "run" {
                        "vita-thread-cpu"
                    } else {
                        "vita-process"
                    },
                    if render { "display" } else { "capture" },
                    "-",
                ));
            } else if render
                && matches!(
                    key,
                    "draws_per_frame"
                        | "gxm_draws_per_frame"
                        | "tex_finds"
                        | "tex_scans"
                        | "vertex_reserves"
                        | "fragment_reserves"
                        | "fragment_kept"
                        | "vertex_reserves_saved"
                        | "heap_allocations"
                        | "heap_failed"
                        | "heap_bad_frees"
                        | "heap_peak"
                )
            {
                run.records.push(Record::new(
                    "aggregate",
                    &format!("render.{key}"),
                    number(value)?,
                    if key == "heap_peak" { "bytes" } else { "count" },
                    "vita-process",
                    "display",
                    "-",
                ));
            } else if render
                && matches!(
                    key,
                    "hashed_kb_per_frame"
                        | "texture_kb"
                        | "arena_kb"
                        | "free_user_kb"
                        | "free_cdram_kb"
                        | "pool_kb"
                )
            {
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
                    "frames"
                        | "fallback_frames"
                        | "cpu_frames"
                        | "moved_on_frames"
                        | "decodes"
                        | "refreshes"
                        | "evictions"
                        | "target_evictions"
                        | "create_failures"
                        | "pool_waits"
                        | "reserve_failures"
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
    let mut pending = None;
    if text
        .lines()
        .any(|l| l.starts_with("gb") && !l.starts_with("gb1\t"))
    {
        return Err("unsupported live record version".into());
    }
    // The recorder's own clock readings must agree with the metadata.
    for line in text.lines().filter(|l| l.starts_with("env\t")) {
        let f: Vec<_> = line.split('\t').collect();
        let [_, key @ ("cpu_mhz" | "gpu_mhz" | "bus_mhz"), low, high] = f.as_slice() else {
            return Err("malformed env record".into());
        };
        if low != high {
            return Err(format!("{key} changed during the sample: {low} to {high}"));
        }
        if run.meta.get(*key).map(String::as_str) != Some(*low) {
            return Err(format!(
                "{key} was {low} during the sample, not as in the metadata"
            ));
        }
    }
    for line in text.lines().filter(|l| l.starts_with("gb1\t")) {
        let f: Vec<_> = line.split('\t').collect();
        if f.len() != 4 {
            return Err("malformed gb1 record".into());
        }
        if ended {
            return Err("gb1 data after end marker".into());
        }
        if f[1] == "seen" {
            // The time at which the plugin got to know of a game flip. Only the real-game test uses it.
            if number(f[2])?.is_none() {
                return Err("missing time of a seen flip".into());
            }
            continue;
        }
        if pending.is_some() && f[1] != "queue_latency" {
            return Err("missing paired queue latency".into());
        }
        if f[1] == "end" && f[2] == "0" && f[3] == "0" {
            ended = true;
            continue;
        }
        if f[1] == "queue_latency" {
            if pending.take() != Some(f[3]) || number(f[2])?.is_none() {
                return Err("unpaired or missing queue latency".into());
            }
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
        if let Some((name, clock, lane)) = match f[1] {
            "capture_cpu" => Some(("capture.cpu", "vita-process", "capture")),
            "capture_run" => Some(("capture.run", "vita-thread-cpu", "capture")),
            "capture_copy" => Some(("capture.copy", "vita-process", "capture")),
            "stream_wait" => Some(("capture.stream_wait", "vita-process", "capture")),
            "recorder_busy" => Some(("recorder.busy", "vita-process", "recorder")),
            "copy_bytes" => Some(("capture.direct_bytes", "vita-process", "capture")),
            _ => None,
        } {
            run.records.push(Record::new(
                if f[1] == "copy_bytes" {
                    "counter"
                } else {
                    "duration"
                },
                name,
                number(f[2])?,
                if f[1] == "copy_bytes" { "bytes" } else { "us" },
                clock,
                lane,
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
        if name != "game" {
            pending = Some(f[3]);
        }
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

/// ge-gxm app/main.c CASE/SUITE output at f604b2d; render + sync + readback batch timing.
pub fn import_ge_gxm(run: &mut Run, text: &str) -> Result<usize> {
    if run
        .meta
        .get("boundary")
        .is_none_or(|v| v != "render-readback")
    {
        return Err("ge-gxm requires boundary=render-readback".into());
    }
    let scale = match run.meta.get("resolution").map(String::as_str) {
        Some("480x272") => "1",
        Some("960x544") => "2",
        _ => return Err("unsupported ge-gxm resolution".into()),
    };
    let mut count = 0;
    let mut ended = false;
    let mut cases = BTreeSet::new();
    let before = run.records.len();
    for line in text.lines() {
        let fields: BTreeMap<_, _> = line
            .split_whitespace()
            .filter_map(|s| s.split_once('='))
            .collect();
        if line.starts_with("CASE ") && !ended {
            count += 1;
            let case_scale = fields.get("scale").ok_or("missing scale")?;
            if !matches!(*case_scale, "1" | "2") {
                return Err("invalid case scale".into());
            }
            let id = line.split_whitespace().nth(1).ok_or("missing case ID")?;
            id.parse::<u32>().map_err(|_| "invalid case ID")?;
            if !cases.insert((*case_scale, id)) {
                return Err("duplicate case ID/scale".into());
            }
            for key in ["rc", "mismatches"] {
                if fields.get(key) != Some(&"0") {
                    return Err("failed ge-gxm case".into());
                }
            }
            let n = fields
                .get("iterations")
                .ok_or("missing iterations")?
                .parse::<u32>()
                .map_err(|_| "invalid iterations")?;
            if n == 0 {
                return Err("zero iterations".into());
            }
            let elapsed = number(fields.get("elapsed_us").ok_or("missing elapsed_us")?)?
                .ok_or("missing elapsed_us")?;
            if fields.get("scale") == Some(&scale) {
                let key = format!("ge_gxm.case_{id}.iterations");
                if run.meta.get(&key).is_some_and(|v| v != &n.to_string()) {
                    return Err("mixed case iteration counts".into());
                }
                run.meta.insert(key, n.to_string());
                run.records.push(Record::new(
                    "aggregate",
                    &format!("ge_gxm.case_{id}.render_readback.batch_mean"),
                    Some(elapsed / n as f64 / 1000.),
                    "ms",
                    "vita-process",
                    "conformance",
                    "-",
                ));
            }
        } else if line.starts_with("SUITE ") {
            if ended
                || fields.get("failed") != Some(&"0")
                || fields.get("cases").and_then(|v| v.parse::<usize>().ok()) != Some(count)
            {
                return Err("failed or incomplete ge-gxm suite".into());
            }
            ended = true;
        } else if (line.starts_with("STOP ") || line.starts_with("DONE "))
            && (fields.get("rc") != Some(&"0") || fields.get("cleanup").is_some_and(|v| *v != "0"))
        {
            return Err("ge-gxm session failed".into());
        }
    }
    if !ended || before == run.records.len() {
        return Err("no complete ge-gxm suite".into());
    }
    Ok(run.records.len() - before)
}
