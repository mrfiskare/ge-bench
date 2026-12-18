// SPDX-License-Identifier: GPL-3.0-or-later
use std::process::Command;
fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_ge-bench"))
}
fn example(name: &str) -> String {
    format!("{}/examples/{name}", env!("CARGO_MANIFEST_DIR"))
}
#[test]
fn report_cli_and_comparison_work() {
    let result = cli()
        .args([
            "report",
            &example("synthetic.tsv"),
            &example("synthetic.tsv"),
        ])
        .output()
        .unwrap();
    assert!(result.status.success());
    let text = String::from_utf8(result.stdout).unwrap();
    assert!(text.contains("SYNTHETIC"));
    assert!(text.contains("+0.00%"));
}
#[test]
fn summary_cli_is_valid_schema() {
    let result = cli()
        .args(["summary", &example("synthetic.tsv")])
        .output()
        .unwrap();
    assert!(result.status.success());
    ge_bench::Run::parse(&String::from_utf8(result.stdout).unwrap()).unwrap();
}
#[test]
fn bad_cli_fails() {
    assert!(!cli().arg("unknown").output().unwrap().status.success());
    assert!(!cli()
        .args(["validate", "nonexistent.tsv"])
        .output()
        .unwrap()
        .status
        .success());
}
#[test]
fn corpus_absent_is_explicit_skip_and_update_is_rejected() {
    let result = cli()
        .args(["regression", "unused"])
        .env_remove("NATIVERES_TESTS")
        .env_remove("NATIVERES_UPDATE_EXPECTED")
        .output()
        .unwrap();
    assert!(result.status.success());
    assert!(String::from_utf8(result.stderr).unwrap().contains("SKIP"));
    assert!(!cli()
        .args(["regression", "unused"])
        .env("NATIVERES_UPDATE_EXPECTED", "1")
        .output()
        .unwrap()
        .status
        .success());
}

#[test]
fn all_adapters_through_cli_reject_bad_inputs_and_roundtrip_outputs() {
    let dir = std::env::temp_dir().join(format!("ge-bench-adapters-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let meta = dir.join("meta.tsv");
    let input = dir.join("input.log");
    let out = dir.join("out.tsv");
    for (adapter, boundary, text) in [
        ("replay", "capture-batch", "full: 12us per frame, 1 draws (10 runs)\n"),
        ("capture", "capture-log", "frame=1 cpu=12us run=10us copy=2us/1x/1direct/4k stream=0waited/3busy draws=1 cmds=6 dropped=0\n"),
        ("render", "render-window", "frames=1 avg_total=12us gpu=0us convert=0us evictions=0 texture_kb=4\n"),
        ("diagnostics", "diagnostic-label", "GAME 60 DRAWN 30 LOW 30\nHELD 30 SKIP 0 GAP 33\nCPU 1.0 MAX 2.0 SWAP 0.1\n"),
        ("live", "display-setbuf", "gb1\tgame\t1\t1\ngb1\tnative\t2\t1\ngb1\tqueue_latency\t1\t1\ngb1\tend\t0\t0\n"),
        ("ge-gxm", "render-readback", "CASE 0 clear scale=2 pixels=522240 mismatches=0 rc=0 iterations=4 elapsed_us=100\nSUITE cases=1 failed=0\n"),
    ] {
        let mut r = ge_bench::Run::parse(include_str!("../examples/host-meta.tsv")).unwrap();
        r.meta.insert("boundary".into(), boundary.into());
        std::fs::write(&meta, r.encode()).unwrap();
        std::fs::write(&input, text).unwrap();
        let result = cli().args(["import", adapter]).arg(&meta).arg(&input).arg(&out).output().unwrap();
        assert!(result.status.success(), "{adapter}: {}", String::from_utf8_lossy(&result.stderr));
        for command in ["validate", "report", "summary"] {
            assert!(cli().arg(command).arg(&out).output().unwrap().status.success());
        }
        std::fs::write(&input, "unsupported input").unwrap();
        assert!(!cli().args(["import", adapter]).arg(&meta).arg(&input).arg(&out).output().unwrap().status.success());
    }
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn merge_and_gate_work_through_the_cli() {
    let dir = std::env::temp_dir().join(format!("ge-bench-merge-{}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let file = |name: &str| dir.join(name).to_string_lossy().into_owned();
    let meta = std::fs::read_to_string(example("host-meta.tsv")).unwrap();
    for (name, value) in [("a", "10"), ("b", "20"), ("slow", "30")] {
        let row = format!("aggregate\tdraw\t{value}\tms\ttest\ttest\t-\n");
        std::fs::write(file(name), format!("{}\n{row}", meta.trim_end())).unwrap();
    }
    let run = |args: &[&str]| cli().args(args).output().unwrap();
    assert!(run(&["merge", &file("ab"), &file("a"), &file("b")])
        .status
        .success());
    let merged = run(&["summary", &file("ab")]);
    assert!(String::from_utf8(merged.stdout)
        .unwrap()
        .contains("draw.mean\t15\tms"));
    assert!(run(&["gate", &file("ab"), &file("ab"), "0"])
        .status
        .success());
    assert!(!run(&["gate", &file("ab"), &file("slow"), "5"])
        .status
        .success());
    std::fs::write(
        file("other"),
        meta.replace("480x272", "960x544")
            .replace("uncontrolled", "na"),
    )
    .unwrap();
    assert!(!run(&["merge", &file("x"), &file("a"), &file("other")])
        .status
        .success());
    std::fs::remove_dir_all(dir).unwrap();
}
