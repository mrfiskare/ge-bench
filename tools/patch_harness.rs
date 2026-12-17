// SPDX-License-Identifier: GPL-3.0-or-later
//! Host simulation of device calls; compiles the ACTUAL patch module against NativeRes core.
//! This verifies recording logic and bounded buffers, not Vita ABI or hardware timing.
mod bench_measure;
mod sys {
    use std::{ffi::c_void, sync::Mutex};
    pub static OUTPUT: Mutex<Vec<u8>> = Mutex::new(Vec::new());
    pub const SCE_O_WRONLY: i32 = 1;
    pub const SCE_O_CREAT: i32 = 2;
    pub const SCE_O_TRUNC: i32 = 4;
    #[allow(non_snake_case)]
    pub unsafe fn sceIoOpen(_: *const u8, _: i32, _: i32) -> i32 {
        1
    }
    #[allow(non_snake_case)]
    pub unsafe fn sceIoWrite(_: i32, bytes: *const c_void, n: u32) -> i32 {
        // Deliberately partial writes exercise the production drain loop.
        let n = n.min(13);
        OUTPUT
            .lock()
            .unwrap()
            .extend_from_slice(std::slice::from_raw_parts(bytes as *const u8, n as usize));
        n as i32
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
        for scenario in ["normal", "overflow", "clock", "identity", "queue-full"] {
            assert!(std::process::Command::new(std::env::current_exe().unwrap())
                .arg(scenario)
                .status()
                .unwrap()
                .success());
        }
        println!("5 patch scenarios passed (simulated syscalls, actual NativeRes rings)");
        return;
    }
    use bench_measure::*;
    game(100, u32::MAX - 1000, 1);
    // Warmup is excluded; wrapping PSP time remains monotonic after unwrapping.
    queue(10, 1000, 1, true);
    presented(10, 2000);
    game(30_000_100, 29_998_999, 2);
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
    if scenario == "normal" {
        assert!(text.contains("gb1\tgame\t4324966295\t2\n"));
        assert_eq!(text.matches("gb1\tnative\t").count(), 2);
        assert_eq!(text.matches("gb1\trepeat\t").count(), 1);
        assert_eq!(text.matches("gb1\tfallback\t").count(), 1);
        assert_eq!(text.matches("gb1\tqueue_latency\t1000\t").count(), 4);
        // End marker may be a partial syscall write too: production must handle it.
        assert!(text.ends_with("gb1\tend\t0\t0\n"));
        assert!(!text.contains("error"));
    } else {
        assert!(text.ends_with("gb1\terror\t0\t0\n"));
    }
    println!("PASS patch {scenario}");
}
