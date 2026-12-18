// SPDX-License-Identifier: GPL-3.0-or-later
use ge_bench::{
    import_diagnostics, import_ge_gxm, import_live, import_log, import_replay, markdown, parity,
    regressions, summarize, Result, Run,
};
use std::{
    env, fs,
    path::Path,
    process::{Command, ExitCode},
};

const HELP: &str = "ge-bench commands:
  validate RUN.tsv
  report RUN.tsv [OTHER.tsv]             Markdown to stdout
  summary RUN.tsv                        versioned TSV to stdout
  gate BEFORE.tsv AFTER.tsv PERCENT      fails if a metric got worse by more than PERCENT
  parity VITA.tsv VITA3K.tsv             same ge-gxm cases passed on both; times not compared
  merge OUT.tsv RUN.tsv...               repeated runs with identical metadata, as one
  import replay|capture|render|diagnostics|live|ge-gxm META.tsv INPUT.log OUT.tsv
  replay META.tsv EXECUTABLE DUMP MODE WARMUP_BATCHES SAMPLES RUNS OUT.tsv
  regression NATIVERES_ROOT              delegates existing corpus test
  fixture NATIVERES_ROOT OUT.bin          synthetic dump via upstream writer
  fixture-suite NATIVERES_ROOT OUT_DIR    six generated workloads via upstream writer
  patch-test NATIVERES_ROOT all           host-check actual measurement module
Metadata file: ge-bench TSV header and metadata rows; no records.
Replay uses the supplied existing NativeRes binary, never a renderer in ge-bench.
";

fn load(p: &str) -> Result<Run> {
    Run::parse(&fs::read_to_string(p).map_err(|e| format!("{p}: {e}"))?)
}
fn save(p: &str, r: &Run) -> Result<()> {
    r.validate()?;
    fs::write(p, r.encode()).map_err(|e| e.to_string())
}
fn positive(s: &str) -> Result<u32> {
    s.parse::<u32>()
        .ok()
        .filter(|n| *n > 0)
        .ok_or_else(|| format!("expected positive integer: {s}"))
}
fn execute() -> Result<()> {
    let a: Vec<_> = env::args().skip(1).collect();
    match a.iter().map(String::as_str).collect::<Vec<_>>().as_slice() {
        [] | ["help"] | ["--help"] => print!("{HELP}"),
        ["validate", p] => {
            let r = load(p)?;
            println!("valid: {} records", r.records.len());
        }
        ["report", p] => print!("{}", markdown(&load(p)?, None)?),
        ["report", p, q] => print!("{}", markdown(&load(p)?, Some(&load(q)?))?),
        ["summary", p] => print!("{}", summarize(&load(p)?)?.encode()),
        ["gate", p, q, percent] => {
            let percent = percent
                .parse()
                .map_err(|_| format!("expected a percentage: {percent}"))?;
            let (judged, worse) = regressions(&load(p)?, &load(q)?, percent)?;
            if !worse.is_empty() {
                return Err(format!(
                    "{} of {judged} metrics regressed by more than {percent}%:\n  {}",
                    worse.len(),
                    worse.join("\n  ")
                ));
            }
            println!("PASS: none of {judged} metrics regressed by more than {percent}%");
        }
        ["parity", p, q] => {
            let n = parity(&load(p)?, &load(q)?)?;
            println!(
                "PASS: the same {n} ge-gxm cases completed on both platforms; timings not compared"
            );
        }
        ["merge", out, first, rest @ ..] => {
            let mut all = load(first)?;
            for p in rest {
                let run = load(p)?;
                if run.meta != all.meta {
                    return Err(format!("{p}: metadata differs from {first}"));
                }
                if run.records.iter().any(|r| r.kind == "event") {
                    return Err("recordings with events cannot be merged".into());
                }
                all.records.extend(run.records);
            }
            save(out, &all)?;
        }
        [command @ ("fixture" | "fixture-suite" | "patch-test"), root, out] => {
            let root = fs::canonicalize(root).map_err(|e| e.to_string())?;
            let core = root.join("core").to_string_lossy().replace('\\', "/");
            if core.contains(['\"', '\n', '\r']) {
                return Err("unsupported source path".into());
            }
            let scratch = env::temp_dir().join(format!("ge-bench-fixture-{}", std::process::id()));
            fs::create_dir(&scratch).map_err(|e| e.to_string())?;
            let result = (|| -> Result<()> {
                fs::write(scratch.join("Cargo.toml"),format!("[package]\nname=\"ge-bench-fixture\"\nversion=\"0.0.0\"\nedition=\"2021\"\n[[bin]]\nname=\"fixture\"\npath=\"main.rs\"\n[dependencies]\nnativeres-core={{path=\"{core}\"}}\n")).map_err(|e|e.to_string())?;
                fs::write(scratch.join("analysis.rs"), include_str!("lib.rs"))
                    .map_err(|e| e.to_string())?;
                fs::write(
                    scratch.join("host-meta.tsv"),
                    include_str!("../examples/host-meta.tsv"),
                )
                .map_err(|e| e.to_string())?;
                fs::write(
                    scratch.join("main.rs"),
                    if *command != "patch-test" {
                        include_str!("../tools/native_fixture.rs")
                    } else {
                        include_str!("../tools/patch_harness.rs")
                    },
                )
                .map_err(|e| e.to_string())?;
                fs::write(
                    scratch.join("bench_measure.rs"),
                    include_str!("../patches/bench_measure.rs"),
                )
                .map_err(|e| e.to_string())?;
                let out = if *command != "patch-test" {
                    env::current_dir().map_err(|e| e.to_string())?.join(out)
                } else {
                    Path::new(out).to_path_buf()
                };
                let status = Command::new("cargo")
                    .args(["run", "--release", "--manifest-path"])
                    .arg(scratch.join("Cargo.toml"))
                    .arg("--")
                    .arg(out)
                    .args(if *command == "fixture-suite" {
                        vec!["suite"]
                    } else {
                        vec![]
                    })
                    .env("RUST_MIN_STACK", "16777216")
                    .status()
                    .map_err(|e| e.to_string())?;
                if !status.success() {
                    return Err("upstream fixture generator failed".into());
                }
                Ok(())
            })();
            let _ = fs::remove_dir_all(scratch);
            result?;
        }
        ["import", kind, meta, input, out] => {
            let mut r = load(meta)?;
            if !r.records.is_empty() {
                return Err("metadata template must have no records".into());
            }
            let text = fs::read_to_string(input).map_err(|e| e.to_string())?;
            match *kind {
                "replay" => {
                    import_replay(&mut r, &text)?;
                }
                "render" => {
                    import_log(&mut r, &text, true)?;
                }
                "capture" => {
                    import_log(&mut r, &text, false)?;
                }
                "live" => {
                    import_live(&mut r, &text)?;
                }
                "diagnostics" => {
                    import_diagnostics(&mut r, &text)?;
                }
                "ge-gxm" => {
                    import_ge_gxm(&mut r, &text)?;
                }
                _ => return Err("unknown adapter".into()),
            }
            save(out, &r)?;
        }
        ["replay", meta, executable, dump, mode, warm, samples, runs, out] => {
            let mut r = load(meta)?;
            if !r.records.is_empty()
                || r.meta["platform"] != "host"
                || r.meta["boundary"] != "capture-batch"
            {
                return Err("replay needs empty host/capture-batch metadata".into());
            }
            if !matches!(*mode, "walk" | "stats" | "produce" | "full") {
                return Err("invalid replay mode".into());
            }
            let warm: u32 = warm.parse().map_err(|_| "invalid warmup count")?;
            let samples = positive(samples)?;
            let runs = positive(runs)?;
            let exe = fs::canonicalize(executable).map_err(|e| e.to_string())?;
            let dump = fs::canonicalize(dump).map_err(|e| e.to_string())?;
            // Experiments that deliberately change rendering must never leak in from a shell.
            let start = std::time::Instant::now();
            let mut warm_ms = 0;
            for i in 0..warm.checked_add(samples).ok_or("batch count overflow")? {
                let output = Command::new(&exe)
                    .arg(&dump)
                    .args(["--bench", &runs.to_string(), mode])
                    .env_remove("NATIVERES_EXPERIMENT")
                    .env_remove("NATIVERES_CYCLES")
                    .env_remove("NATIVERES_LIGHTS")
                    .env_remove("NATIVERES_TEXGEN_RUNS")
                    .output()
                    .map_err(|e| e.to_string())?;
                if !output.status.success() {
                    return Err(format!(
                        "replay failed: {}",
                        String::from_utf8_lossy(&output.stderr)
                    ));
                }
                if i < warm {
                    warm_ms = start.elapsed().as_millis();
                    continue;
                }
                let imported = import_replay(
                    &mut r,
                    &String::from_utf8(output.stdout).map_err(|e| e.to_string())?,
                )?;
                if imported != 1
                    || r.meta.get("batch_runs") != Some(&runs.to_string())
                    || r.records
                        .last()
                        .is_none_or(|x| x.name != format!("capture.{mode}.batch_mean"))
                {
                    return Err("replay returned unexpected mode".into());
                }
            }
            r.meta.insert("warmup_ms".into(), warm_ms.to_string());
            r.meta.insert(
                "window_ms".into(),
                (start.elapsed().as_millis() - warm_ms).to_string(),
            );
            r.meta.insert("warmup_batches".into(), warm.to_string());
            r.meta.insert("sample_batches".into(), samples.to_string());
            r.meta.insert("replay_mode".into(), mode.to_string());
            r.meta.insert("experiment".into(), "0".into());
            save(out, &r)?;
            eprintln!("measured {samples} process-isolated batches; durations are batch means, not presentation frametimes");
        }
        ["regression", root] => {
            if env::var_os("NATIVERES_UPDATE_EXPECTED").is_some() {
                return Err(
                    "unset NATIVERES_UPDATE_EXPECTED; validation must not rewrite baselines".into(),
                );
            }
            let Some(corpus) = env::var_os("NATIVERES_TESTS") else {
                eprintln!("SKIP: NATIVERES_TESTS not configured; no corpus validation performed");
                return Ok(());
            };
            let corpus = fs::canonicalize(Path::new(&corpus)).map_err(|e| e.to_string())?;
            if !corpus.join("dumps").is_dir()
                || !corpus.join("expected.txt").is_file()
                || !corpus.join("expected-raw.txt").is_file()
            {
                return Err("configured corpus lacks dumps or accepted baselines".into());
            }
            let has_dump = fs::read_dir(corpus.join("dumps"))
                .map_err(|e| e.to_string())?
                .filter_map(std::result::Result::ok)
                .filter(|e| e.path().is_dir())
                .any(|game| {
                    fs::read_dir(game.path())
                        .into_iter()
                        .flatten()
                        .filter_map(std::result::Result::ok)
                        .any(|e| {
                            e.path().is_file() && e.path().extension().is_some_and(|x| x == "bin")
                        })
                });
            if !has_dump {
                return Err("configured corpus has no frame dumps; no validation performed".into());
            }
            let cwd = env::current_dir().map_err(|e| e.to_string())?;
            let target = env::var_os("CARGO_TARGET_DIR")
                .map_or_else(|| cwd.join("target/nativeres"), |p| cwd.join(p));
            let status = Command::new("cargo")
                .current_dir(root)
                .env("NATIVERES_TESTS", &corpus)
                .env("CARGO_TARGET_DIR", target)
                .args([
                    "test",
                    "--release",
                    "--locked",
                    "-p",
                    "nativeres-replay",
                    "--test",
                    "regression",
                    "--",
                    "--nocapture",
                ])
                .status()
                .map_err(|e| e.to_string())?;
            if !status.success() {
                return Err("NativeRes regression failed".into());
            }
        }
        _ => return Err(HELP.into()),
    }
    Ok(())
}
fn main() -> ExitCode {
    match execute() {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("ge-bench: {e}");
            ExitCode::FAILURE
        }
    }
}
