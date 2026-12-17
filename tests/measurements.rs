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
    assert_eq!(r.records[0].value, Some(125.3));
    assert_eq!(r.records[0].unit, "us");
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
        "frame=1 rec=1 dt=16.6ms cpu=123us run=150us copy=20us/2x draws=12 cmds=100 dropped=2",
        false,
    )
    .unwrap();
    assert_eq!(r.records.len(), 5);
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
        "noise\ngb1\tgame\t1\t1\ngb1\tnative\t50\t1\ngb1\trepeat\t60\t1\ngb1\tend\t0\t0\n",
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
