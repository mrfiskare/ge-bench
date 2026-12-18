// SPDX-License-Identifier: GPL-3.0-or-later
use ge_bench::*;

fn base() -> Run {
    Run::parse(include_str!("../examples/host-meta.tsv")).unwrap()
}
fn event(name: &str, time: f64, id: &str) -> Record {
    Record::new("event", name, Some(time), "us", "test-clock", "test", id)
}

#[test]
fn nearest_rank_and_hand_computed_low() {
    let s = stats(&[1., 2., 3., 4., 5., 6., 7., 8., 9., 10.]).unwrap();
    assert_eq!(
        (s.mean, s.p50, s.p95, s.p99, s.low),
        (5.5, 5., 10., 10., 100.)
    );
    let values: Vec<_> = (1..=101).map(f64::from).collect();
    let s = stats(&values).unwrap();
    assert_eq!((s.p50, s.p95, s.p99), (51., 96., 100.));
    assert_eq!(s.low, 1000. / 100.5);
}
#[test]
fn invalid_frametimes_rejected() {
    for v in [
        vec![],
        vec![0.],
        vec![-1.],
        vec![f64::NAN],
        vec![f64::INFINITY],
    ] {
        assert!(stats(&v).is_err());
    }
}
#[test]
fn missing_is_not_zero() {
    let mut r = base();
    r.records.push(Record::new(
        "duration",
        "zero",
        Some(0.),
        "us",
        "test",
        "test",
        "-",
    ));
    r.records.push(Record::new(
        "duration", "absent", None, "us", "test", "test", "-",
    ));
    let s = summarize(&r).unwrap();
    assert_eq!(
        s.records
            .iter()
            .find(|x| x.name == "zero.mean")
            .unwrap()
            .value,
        Some(0.)
    );
    assert_eq!(
        s.records
            .iter()
            .find(|x| x.name == "absent.mean")
            .unwrap()
            .value,
        None
    );
    assert_eq!(Run::parse(&r.encode()).unwrap(), r);
}
#[test]
fn wrap_and_reset_are_distinguished_conservatively() {
    assert_eq!(unwrap_u32(u32::MAX - 9, 10, 100).unwrap(), 20);
    assert!(unwrap_u32(100, 99, 100).is_err());
    assert!(unwrap_u32(1, 1, 100).is_err());
    assert!(unwrap_u32(1, 2, 1 << 31).is_err());
}
#[test]
fn timestamps_must_be_monotonic_and_exact() {
    for t in [10., 9., f64::NAN, -1., 10.5, (1u64 << 54) as f64] {
        let mut r = base();
        r.records = vec![event("game", 10., "1"), event("game", t, "2")];
        assert!(r.validate().is_err(), "{t}");
    }
}
#[test]
fn duplicate_frame_ids_rejected() {
    let mut r = base();
    r.records = vec![event("game", 1., "1"), event("game", 2., "1")];
    assert!(r.validate().is_err());
}
#[test]
fn fallback_and_repeat_do_not_count_native() {
    let mut r = base();
    r.records = vec![
        event("native", 1., "1"),
        event("repeat", 2., "1"),
        event("fallback", 3., "-"),
        event("native", 4., "2"),
    ];
    let s = summarize(&r).unwrap();
    for (name, n) in [
        ("native.total", 2.),
        ("repeat.total", 1.),
        ("fallback.total", 1.),
    ] {
        assert_eq!(
            s.records.iter().find(|x| x.name == name).unwrap().value,
            Some(n)
        );
    }
}
#[test]
fn repeat_requires_known_frame() {
    let mut r = base();
    r.records = vec![event("repeat", 1., "1")];
    assert!(r.validate().is_err());
}
#[test]
fn mixed_twenty_thirty_sixty_against_sixty_hz() {
    for (hz, step) in [(20, 3), (30, 2), (60, 1)] {
        let mut r = base();
        for i in 0..=60 {
            let id = (i / step).to_string();
            r.records.push(event(
                if i % step == 0 { "native" } else { "repeat" },
                1. + i as f64 * 16667.,
                &id,
            ));
        }
        let s = summarize(&r).unwrap();
        let fps = s
            .records
            .iter()
            .find(|x| x.name == "native.interval_fps")
            .unwrap()
            .value
            .unwrap();
        assert!((fps - hz as f64).abs() < 0.01);
    }
}
#[test]
fn metadata_mismatch_rejected() {
    let a = base();
    for key in REQUIRED
        .iter()
        .filter(|k| !matches!(**k, "build" | "variant"))
    {
        let mut b = a.clone();
        b.meta.insert(key.to_string(), "different".into());
        assert!(compatible(&a, &b).is_err(), "{key}");
    }
    let mut b = a.clone();
    b.meta.insert("variant".into(), "optimized".into());
    assert!(compatible(&a, &b).is_ok());
}
#[test]
fn overlapping_stages_are_never_summed() {
    let mut r = base();
    for (name, n) in [("total", 10.), ("child", 8.), ("grandchild", 6.)] {
        r.records.push(Record::new(
            "duration",
            name,
            Some(n),
            "ms",
            "host",
            "main",
            "-",
        ));
    }
    let report = markdown(&r, None).unwrap();
    assert!(report.contains("never summed"));
    assert!(!report.contains("24.000"));
}
#[test]
fn replay_parses_real_duration_format_without_inventing_percentiles() {
    let mut r = base();
    import_replay(&mut r,"        full:     125.3µs per frame, 2 copies (blocks + lines), 1 draws, 6 vertices (100 runs)\n              hashes deadbeef deadbeef\n").unwrap();
    assert_eq!(r.records[0].value, Some(0.1253));
    assert_eq!(r.records[0].unit, "ms");
    assert!(!summarize(&r)
        .unwrap()
        .records
        .iter()
        .any(|r| r.name.contains("p99")));
    assert!(import_replay(&mut r, "full: 1ms per frame, 0 draws (0 runs)").is_err());
}
#[test]
fn render_gpu_disabled_means_missing() {
    let mut r = base();
    import_log(
        &mut r,
        "frames=12 avg_total=1300us gpu=0us fallback_frames=2 cpu_frames=1 begin=10us",
        true,
    )
    .unwrap();
    assert_eq!(
        r.records
            .iter()
            .find(|r| r.name == "render.finish_wait")
            .unwrap()
            .value,
        None
    );
}

#[test]
fn render_memory_is_bytes_not_a_sum_of_gauges() {
    let mut r = base();
    import_log(
        &mut r,
        "frames=1 texture_kb=32 arena_kb=64 hashed_kb_per_frame=8",
        true,
    )
    .unwrap();
    let value = r
        .records
        .iter()
        .find(|r| r.name == "render.texture_kb.bytes")
        .unwrap();
    assert_eq!(value.unit, "bytes");
    assert_eq!(value.value, Some(32768.));
    assert_eq!(value.kind, "aggregate");
}
#[test]
fn capture_adapter_preserves_local_durations() {
    let mut r = base();
    import_log(
        &mut r,
        "frame=1 rec=1 dt=16.6ms cpu=123us run=150us copy=20us/2x/1direct/4k stream=10waited/20busy draws=12 cmds=100 dropped=2",
        false,
    )
    .unwrap();
    assert_eq!(r.records.len(), 11);
    assert_eq!(
        r.records
            .iter()
            .find(|r| r.name == "capture.run")
            .unwrap()
            .clock,
        "vita-thread-cpu"
    );
    assert!(r.records.iter().all(|r| r.kind != "event"));
}
#[test]
fn invalid_units_and_schema_rejected() {
    let r = base();
    let text = r.encode();
    for bad in [
        text.replace("ge-bench\t1", "ge-bench\t2"),
        format!("{text}meta\tvariant\tfork\n"),
        format!("{text}duration\tx\tNaN\tms\tc\tl\t-\n"),
        format!("{text}duration\tx\t1\tfortnight\tc\tl\t-\n"),
    ] {
        assert!(Run::parse(&bad).is_err());
    }
}
#[test]
fn clocks_and_lanes_not_combined() {
    let mut r = base();
    r.records = vec![event("game", 100., "1")];
    let mut e = event("game", 1., "1");
    e.clock = "other".into();
    r.records.push(e);
    assert!(r.validate().is_ok());
}
#[test]
fn live_measurements_preserve_distinct_clock_domains() {
    let mut r = base();
    r.meta.insert("boundary".into(), "display-setbuf".into());
    import_live(
        &mut r,
        "noise\ngb1\tgame\t1\t1\ngb1\tnative\t50\t1\ngb1\tqueue_latency\t2\t1\ngb1\trepeat\t60\t1\ngb1\tqueue_latency\t2\t1\ngb1\tend\t0\t0\n",
    )
    .unwrap();
    r.validate().unwrap();
    assert_ne!(r.records[0].clock, r.records[1].clock);
    assert!(import_live(&mut r, "gb1\terror\t0\t0").is_err());
}
#[test]
fn golden_report() {
    let r = Run::parse(include_str!("../examples/synthetic.tsv")).unwrap();
    assert_eq!(
        markdown(&r, None).unwrap(),
        include_str!("fixtures/synthetic.md")
    );
}

#[test]
fn live_truncation_is_rejected() {
    let mut r = base();
    r.meta.insert("boundary".into(), "display-setbuf".into());
    assert!(import_live(&mut r, "gb1\tgame\t1\t1\n")
        .unwrap_err()
        .contains("end marker"));
}

#[test]
fn label_is_not_raw_frametime_evidence() {
    let mut r = base();
    import_diagnostics(
        &mut r,
        "GAME 60 DRAWN 59 LOW 30\nHELD 1 SKIP 2 GAP 33\nCPU 1.3 MAX 3.4 SWAP 0.2",
    )
    .unwrap();
    assert_eq!(r.records.len(), 9);
    assert!(!summarize(&r)
        .unwrap()
        .records
        .iter()
        .any(|r| r.name.contains("p99")));
}

#[test]
fn live_boundary_cannot_be_relabelled() {
    assert!(import_live(&mut base(), "gb1\tgame\t1\t1\ngb1\tend\t0\t0\n").is_err());
}

#[test]
fn batch_comparisons_match_work_not_process_startup_time() {
    let mut a = base();
    for (key, value) in [
        ("sample_batches", "10"),
        ("warmup_batches", "2"),
        ("batch_runs", "10000"),
    ] {
        a.meta.insert(key.into(), value.into());
    }
    let mut b = a.clone();
    b.meta.insert("window_ms".into(), "123".into());
    assert!(compatible(&a, &b).is_ok());
    b.meta.insert("batch_runs".into(), "10001".into());
    assert!(compatible(&a, &b).is_err());
}

#[test]
fn invalid_counter_overflow_cannot_escape_as_a_report() {
    let mut r = base();
    for _ in 0..2 {
        r.records.push(Record::new(
            "counter",
            "huge",
            Some(f64::MAX),
            "count",
            "test",
            "test",
            "-",
        ));
    }
    assert!(summarize(&r).is_err());
}

#[test]
fn replay_units_are_normalized_and_provenance_enforced() {
    let mut r = base();
    import_replay(
        &mut r,
        "full: 999us per frame, 1 draws (10 runs)\nfull: 1.001ms per frame, 1 draws (10 runs)",
    )
    .unwrap();
    assert_eq!(r.records[0].unit, r.records[1].unit);
    let summary = summarize(&r).unwrap();
    assert_eq!(
        summary
            .records
            .iter()
            .find(|r| r.name.ends_with(".mean"))
            .unwrap()
            .value,
        Some(1.)
    );
    r.meta.insert("platform".into(), "vita3k".into());
    assert!(import_replay(&mut r, "full: 1ms per frame, x (10 runs)").is_err());
}

#[test]
fn disabled_vertex_timers_are_missing_and_compound_fields_fail_closed() {
    let mut r = base();
    import_log(
        &mut r,
        "frames=1 convert=0us indices=0us evictions=2 pool_waits=3",
        true,
    )
    .unwrap();
    assert!(r
        .records
        .iter()
        .filter(|r| r.kind == "aggregate")
        .all(|r| r.value.is_none()));
    r.meta.insert("drawtiming".into(), "on".into());
    r.records.clear();
    import_log(&mut r, "frames=1 convert=0us", true).unwrap();
    assert_eq!(r.records.last().unwrap().value, Some(0.));
    assert!(import_log(&mut r, "frame=1 copy=20us/2x", false).is_err());
    r.records.clear();
    import_log(&mut r, "frames=0 avg_total=0us convert=0us", true).unwrap();
    assert!(r
        .records
        .iter()
        .filter(|r| r.kind == "aggregate")
        .all(|r| r.value.is_none()));
}

#[test]
fn live_rejects_versions_missing_or_unpaired_latencies_and_late_data() {
    for text in [
        "gb2\tgame\t1\t1\ngb1\tend\t0\t0\n",
        "gb1\tnative\t10\t1\ngb1\tend\t0\t0\n",
        "gb1\tqueue_latency\t2\t1\ngb1\tend\t0\t0\n",
        "gb1\tgame\t1\t1\ngb1\tend\t0\t0\ngb1\tgame\t2\t2\n",
    ] {
        let mut r = base();
        r.meta.insert("boundary".into(), "display-setbuf".into());
        assert!(import_live(&mut r, text).is_err());
    }
}

#[test]
fn ge_gxm_actual_case_grammar_retains_readback_boundary() {
    let mut r = base();
    r.meta.insert("boundary".into(), "render-readback".into());
    let text = "START\nCASE 1 rectangle scale=2 pixels=522240 mismatches=0 rc=0 fault=00000000 first=0,0:000000/000000 iterations=4 elapsed_us=8000\nSUITE cases=1 failed=0\nSTOP rc=0\nDONE rc=0 cleanup=0\n";
    import_ge_gxm(&mut r, text).unwrap();
    assert_eq!(r.records[0].value, Some(2.));
    assert!(import_ge_gxm(
        &mut r.clone(),
        &text.replace("iterations=4", "iterations=8")
    )
    .is_err());
    assert!(!summarize(&r)
        .unwrap()
        .records
        .iter()
        .any(|r| r.name.ends_with("p99")));
    for bad in [
        text.replace("iterations=4", "iterations=0"),
        text.replace("mismatches=0", "mismatches=1"),
        text.replace("cases=1", "cases=2"),
        text.replace("SUITE cases=1 failed=0", ""),
    ] {
        assert!(import_ge_gxm(&mut r.clone(), &bad).is_err());
    }
}

#[test]
fn future_producers_roundtrip_all_optimization_categories() {
    let mut r = base();
    for (name, kind, unit) in [
        ("capture.traversal", "duration", "us"),
        ("copy.transferred", "counter", "bytes"),
        ("queue.wait", "duration", "us"),
        ("texture.decode", "duration", "us"),
        ("texture.upload", "duration", "us"),
        ("cache.hits", "counter", "count"),
        ("cache.misses", "counter", "count"),
        ("cache.evictions", "counter", "count"),
        ("memory.allocations", "counter", "count"),
        ("memory.resident", "aggregate", "bytes"),
        ("command.interpret", "duration", "cycles"),
        ("vertex.process", "duration", "us"),
        ("shader.compile", "duration", "us"),
        ("draw.submit", "duration", "us"),
        ("gpu.wait", "duration", "us"),
        ("present.dropped_observed", "counter", "count"),
    ] {
        r.records.push(Record::new(
            kind,
            name,
            Some(10.),
            unit,
            "producer-local",
            "worker",
            "1",
        ));
    }
    assert_eq!(Run::parse(&r.encode()).unwrap(), r);
    compatible(&r, &r).unwrap();
    assert!(markdown(&r, Some(&r))
        .unwrap()
        .contains("present.dropped_observed.total"));
    let mut bad = r.clone();
    bad.records.push(Record::new(
        "aggregate",
        "capture.traversal",
        Some(10.),
        "us",
        "producer-local",
        "worker",
        "1",
    ));
    assert!(bad.validate().is_err());
}

#[test]
fn wide_comparison_keeps_all_metrics_and_deterministic_order() {
    let mut r = base();
    for i in 0..10000 {
        r.records.push(Record::new(
            "counter",
            &format!("metric{i:05}"),
            Some(1.),
            "count",
            "host",
            "worker",
            "-",
        ));
    }
    let report = markdown(&r, Some(&r)).unwrap();
    assert_eq!(report.matches("+0.00%").count(), 10000);
    assert!(report.find("metric00000").unwrap() < report.find("metric09999").unwrap());
}

#[test]
fn traversal_and_resource_snapshots_keep_their_units_and_aggregation() {
    let mut r = base();
    import_log(&mut r, "frame=1 walk=1.2/0.3/0.4ms", false).unwrap();
    assert_eq!(r.records[0].name, "capture.walk");
    assert_eq!(r.records[0].value, Some(1.2));
    assert_eq!(r.records[0].unit, "ms");
    import_log(
        &mut r,
        "frames=1 heap_allocations=100 heap_peak=4096 fragment_kept=5 gxm_draws_per_frame=8",
        true,
    )
    .unwrap();
    assert_eq!(
        r.records
            .iter()
            .find(|r| r.name == "render.heap_peak")
            .unwrap()
            .unit,
        "bytes"
    );
    assert_eq!(
        r.records
            .iter()
            .find(|r| r.name == "render.heap_allocations")
            .unwrap()
            .kind,
        "aggregate"
    );
    assert!(markdown(&r, None)
        .unwrap()
        .contains("render.fragment_kept.mean"));
}

#[test]
fn live_clock_readings_must_match_metadata() {
    let mut r = base();
    r.meta.insert("boundary".into(), "display-setbuf".into());
    r.meta.insert("cpu_mhz".into(), "444".into());
    let events = "gb1\tgame\t1\t1\ngb1\tend\t0\t0\n";
    assert!(import_live(&mut r.clone(), &format!("env\tcpu_mhz\t444\t444\n{events}")).is_ok());
    for (row, reason) in [
        ("env\tcpu_mhz\t333\t444\n", "changed during"),
        ("env\tcpu_mhz\t333\t333\n", "not as in"),
        ("env\tcolour\t1\t1\n", "malformed"),
    ] {
        let error = import_live(&mut r.clone(), &format!("{row}{events}")).unwrap_err();
        assert!(error.contains(reason), "{error}");
    }
}

fn timed(values: &[(&str, &str, f64, &str)]) -> Run {
    let mut r = base();
    for (kind, name, value, unit) in values {
        r.records.push(Record::new(
            kind,
            name,
            Some(*value),
            unit,
            "test",
            "test",
            "-",
        ));
    }
    r
}

#[test]
fn gate_judges_direction_and_threshold() {
    let before = timed(&[("duration", "draw", 10., "ms")]);
    for (value, allowed, failures) in [(10.4, 5., 0), (10.6, 5., 1), (5., 0., 0), (10., 0., 0)] {
        let after = timed(&[("duration", "draw", value, "ms")]);
        let (judged, worse) = regressions(&before, &after, allowed).unwrap();
        assert_eq!((judged, worse.len()), (1, failures), "{value} {allowed}");
    }
    // Two microseconds are a lot in percent, but nothing in a frame.
    let tiny = |us: f64| timed(&[("duration", "busy", us, "us")]);
    for (value, failures) in [(17., 0), (64., 0), (66., 1)] {
        let (_, worse) = regressions(&tiny(15.), &tiny(value), 5.).unwrap();
        assert_eq!(worse.len(), failures, "{value}");
    }
    // Frame rates are worse when they fall: 60 to 30 FPS.
    let cadence = |gap: f64| {
        let mut r = base();
        r.records = (0..5)
            .map(|i| event("native", 1. + i as f64 * gap, &i.to_string()))
            .collect();
        r
    };
    let (_, worse) = regressions(&cadence(16_667.), &cadence(33_333.), 5.).unwrap();
    assert!(worse.iter().any(|w| w.starts_with("native.interval_fps")));
    assert!(regressions(&cadence(33_333.), &cadence(16_667.), 5.)
        .unwrap()
        .1
        .is_empty());
}

#[test]
fn gate_rejects_what_it_cannot_judge() {
    let run = timed(&[("duration", "draw", 10., "ms")]);
    assert!(regressions(&run, &run, -1.).is_err());
    assert!(regressions(&run, &run, f64::NAN).is_err());
    let bytes = timed(&[("counter", "copied", 10., "bytes")]);
    assert!(regressions(&bytes, &bytes, 5.).is_err());
    let mut absent = run.clone();
    absent.records[0].value = None;
    assert_eq!(
        regressions(&run, &absent, 5.).unwrap_err(),
        "the runs have no metric that can be judged"
    );
}

#[test]
fn parity_compares_cases_not_times() {
    let log = |us: u32| {
        format!("CASE 1 rectangle scale=2 mismatches=0 rc=0 iterations=4 elapsed_us={us}\nSUITE cases=1 failed=0\n")
    };
    let mut vita = base();
    vita.meta
        .insert("boundary".into(), "render-readback".into());
    let mut emulator = vita.clone();
    emulator.meta.insert("platform".into(), "vita3k".into());
    import_ge_gxm(&mut vita, &log(8000)).unwrap();
    import_ge_gxm(&mut emulator, &log(80)).unwrap();
    assert_eq!(parity(&vita, &emulator).unwrap(), 1);
    assert!(parity(&vita, &vita).is_err());
    let mut other = emulator.clone();
    other
        .meta
        .insert("ge_gxm.case_2.iterations".into(), "4".into());
    assert!(parity(&vita, &other).is_err());
    emulator.meta.insert("package".into(), "other".into());
    assert!(parity(&vita, &emulator).is_err());
}
