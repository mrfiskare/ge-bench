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
