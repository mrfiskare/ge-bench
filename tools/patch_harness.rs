// SPDX-License-Identifier: GPL-3.0-or-later
//! Host simulation of device calls; compiles the ACTUAL patch module against NativeRes core.
//! This verifies recording logic and bounded buffers, not Vita ABI or hardware timing.
#[allow(dead_code)]
mod analysis;
mod bench_measure;
mod sys {
    use std::{ffi::c_void, sync::Mutex};
    pub static OUTPUT: Mutex<Vec<u8>> = Mutex::new(Vec::new());
    pub static FAIL_OPEN: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
    pub static FAIL_WRITE: std::sync::atomic::AtomicBool =
        std::sync::atomic::AtomicBool::new(false);
    pub const SCE_O_WRONLY: i32 = 1;
    pub const SCE_O_CREAT: i32 = 2;
    pub const SCE_O_TRUNC: i32 = 4;
    #[allow(non_snake_case)]
    pub unsafe fn sceIoOpen(_: *const u8, _: i32, _: i32) -> i32 {
        if FAIL_OPEN.load(std::sync::atomic::Ordering::Relaxed) {
            return -1;
        }
        1
    }
    #[allow(non_snake_case)]
    pub unsafe fn sceIoWrite(_: i32, bytes: *const c_void, n: u32) -> i32 {
        if FAIL_WRITE.load(std::sync::atomic::Ordering::Relaxed) {
            return -1;
        }
        // Deliberately partial writes exercise the production drain loop.
        let n = n.min(13);
        OUTPUT
            .lock()
            .unwrap()
            .extend_from_slice(std::slice::from_raw_parts(bytes as *const u8, n as usize));
        n as i32
    }
    #[allow(non_snake_case)]
    pub unsafe fn sceKernelPowerTick(_: i32) -> i32 {
        0
    }
    #[allow(non_snake_case)]
    pub unsafe fn scePowerGetArmClockFrequency() -> i32 {
        444
    }
    #[allow(non_snake_case)]
    pub unsafe fn scePowerGetGpuClockFrequency() -> i32 {
        111
    }
    #[allow(non_snake_case)]
    pub unsafe fn scePowerGetBusClockFrequency() -> i32 {
        222
    }
    #[allow(non_snake_case)]
    pub unsafe fn sceIoClose(_: i32) -> i32 {
        0
    }
}
mod user_log {
    pub fn line(text: std::fmt::Arguments) {
        println!("{text}");
    }
}
fn main() {
    let scenario = std::env::args().nth(1).unwrap();
    if scenario == "all" {
        for scenario in [
            "normal",
            "overflow",
            "clock",
            "identity",
            "queue-full",
            "failed",
            "late",
            "reordered",
            "capacity",
            "missing-callback",
            "open-failed",
            "write-failed",
        ] {
            assert!(std::process::Command::new(std::env::current_exe().unwrap())
                .arg(scenario)
                .status()
                .unwrap()
                .success());
        }
        println!(
            "12 patch scenarios passed (actual recorder -> importer -> report; simulated syscalls)"
        );
        return;
    }
    use bench_measure::*;
    game(100, u32::MAX - 1000, 1);
    // Warmup is excluded; wrapping PSP time remains monotonic after unwrapping.
    queue(10, 1000, 1, true);
    presented(10, 2000);
    game(30_000_100, 29_998_999, 2);
    capture(30_000_100, 2, [100, 80, 20, 10, 30, 4096]);
    queue(10, 30_000_101, 2, true);
    presented(10, 30_001_101);
    queue(20, 30_016_800, 2, true);
    presented(20, 30_017_800);
    queue(10, 30_033_400, 3, false);
    presented(10, 30_034_400);
    queue(20, 30_050_100, 4, true);
    presented(20, 30_051_100);
    match scenario.as_str() {
        "overflow" => {
            for i in 0..20_000 {
                queue(10, 31_000_000 + i, 5 + i as u32, true);
                presented(10, 31_000_001 + i);
            }
        }
        "clock" => game(31_000_000, 29_998_998, 3),
        "identity" => {
            queue(10, 31_000_000, 5, true);
            presented(99, 31_000_001);
        }
        "queue-full" => {
            for i in 0..17 {
                queue(i, 31_000_000 + i as u64, 5, true);
            }
        }
        "failed" => failed(),
        "missing-callback" => queue(10, 31_000_000, 5, true),
        "open-failed" => sys::FAIL_OPEN.store(true, std::sync::atomic::Ordering::Relaxed),
        "write-failed" => sys::FAIL_WRITE.store(true, std::sync::atomic::Ordering::Relaxed),
        "reordered" => {
            queue(10, 31_000_000, 5, true);
            queue(20, 31_001_000, 6, true);
            presented(20, 31_002_000);
        }
        "late" => {
            queue(10, 59_999_999, 5, true);
            presented(10, 60_000_100);
        }
        "capacity" => {
            for i in 0..1800 {
                let now = 30_100_000 + i * 16600;
                game(now, 30_098_899 + (i * 16600) as u32, 5 + i as u32);
                capture(
                    now,
                    5 + i as u32,
                    [16666, 12345, 1000, 1000, 16666, 1048576],
                );
                queue(10, now, 5 + i as u32, true);
                presented(10, now + 1);
            }
        }
        "normal" => (),
        _ => panic!("unknown scenario"),
    }
    assert!(
        sys::OUTPUT.lock().unwrap().is_empty(),
        "no file writes during measurement"
    );
    save(61_000_101);
    let bytes = sys::OUTPUT.lock().unwrap();
    let text = std::str::from_utf8(&bytes).unwrap();
    if matches!(scenario.as_str(), "normal" | "late" | "capacity") {
        assert!(text.contains("gb1\tgame\t4324966295\t2\n"));
        assert!(text.starts_with(
            "env\tcpu_mhz\t444\t444\nenv\tgpu_mhz\t111\t111\nenv\tbus_mhz\t222\t222\n"
        ));
        assert_eq!(
            text.matches("gb1\tnative\t").count(),
            if scenario == "capacity" { 1802 } else { 2 }
        );
        assert_eq!(text.matches("gb1\trepeat\t").count(), 1);
        assert_eq!(text.matches("gb1\tfallback\t").count(), 1);
        assert_eq!(text.matches("gb1\tqueue_latency\t1000\t").count(), 4);
        // End marker may be a partial syscall write too: production must handle it.
        assert!(text.ends_with("gb1\tend\t0\t0\n"));
        assert!(!text.contains("error"));
    } else if matches!(scenario.as_str(), "open-failed" | "write-failed") {
        assert!(!text.contains("gb1\tend"));
    } else {
        assert!(text.ends_with("gb1\terror\t0\t0\n"));
    }
    let mut run = analysis::Run::parse(include_str!("host-meta.tsv")).unwrap();
    run.meta.insert("boundary".into(), "display-setbuf".into());
    run.meta
        .insert("source".into(), "actual-patch-simulated-syscalls".into());
    for (key, mhz) in [("cpu_mhz", "444"), ("gpu_mhz", "111"), ("bus_mhz", "222")] {
        run.meta.insert(key.into(), mhz.into());
    }
    if matches!(scenario.as_str(), "normal" | "late" | "capacity") {
        analysis::import_live(&mut run, text).unwrap();
        run.validate().unwrap();
        let report = analysis::markdown(&run, None).unwrap();
        assert!(report.contains("capture.copy.mean"));
        assert!(report.contains("native.total"));
        analysis::Run::parse(&analysis::summarize(&run).unwrap().encode()).unwrap();
    } else {
        assert!(analysis::import_live(&mut run, text).is_err());
    }
    println!("PASS patch {scenario}");
}
