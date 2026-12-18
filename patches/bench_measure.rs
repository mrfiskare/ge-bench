// SPDX-License-Identifier: GPL-3.0-or-later
//! Optional finite measurement session. One existing SPSC ring per producer.
//! Copy to vita/src/bench_measure.rs after applying nativeres-measure.patch.
use core::fmt::Write;
use core::sync::atomic::{AtomicU32, AtomicU64, Ordering};
use nativeres_core::{log_ring::LogRing, report::TextBuffer};

const WARMUP_US: u64 = 30_000_000;
const SAMPLE_US: u64 = 30_000_000;
static START: AtomicU64 = AtomicU64::new(0);
static GAME: LogRing<{ 256 * 1024 }> = LogRing::new();
static DISPLAY: LogRing<{ 256 * 1024 }> = LogRing::new();
static STAGES: LogRing<{ 512 * 1024 }> = LogRing::new();
static LAST_NOW: AtomicU64 = AtomicU64::new(0);
static LAST_GAME: AtomicU32 = AtomicU32::new(0);
static GAME_TIME: AtomicU64 = AtomicU64::new(0);
static LAST_NATIVE: AtomicU32 = AtomicU32::new(0);
static HAVE_NATIVE: AtomicU32 = AtomicU32::new(0);
static SAVED: AtomicU32 = AtomicU32::new(0);
static CLOCK_ERROR: AtomicU32 = AtomicU32::new(0);
/// Lowest and highest ARM, GPU and bus clock (MHz) seen during the sample.
static CLOCKS: [[AtomicU32; 2]; 3] = [const { [AtomicU32::new(u32::MAX), AtomicU32::new(0)] }; 3];
static CLOCK_READS: AtomicU32 = AtomicU32::new(0);
static FLIPS: AtomicU32 = AtomicU32::new(0);
// Display producer -> GXM callback consumer. A bounded identity FIFO, no waits.
struct Slot {
    buffer: AtomicU32,
    frame: AtomicU32,
    native: AtomicU32,
    time: AtomicU64,
}
impl Slot {
    const fn new() -> Self {
        Self {
            buffer: AtomicU32::new(0),
            frame: AtomicU32::new(0),
            native: AtomicU32::new(0),
            time: AtomicU64::new(0),
        }
    }
}
static SLOTS: [Slot; 16] = [const { Slot::new() }; 16];
static HEAD: AtomicU32 = AtomicU32::new(0);
static TAIL: AtomicU32 = AtomicU32::new(0);

fn sampling(now: u64) -> bool {
    let start = START.load(Ordering::Acquire);
    start != 0 && now >= start + WARMUP_US && now < start + WARMUP_US + SAMPLE_US
}

fn append<const N: usize>(ring: &LogRing<N>, kind: &str, time: u64, id: u32) {
    let mut bytes = [0u8; 80];
    let mut text = TextBuffer::new(&mut bytes);
    let _ = writeln!(text, "gb1\t{kind}\t{time}\t{id}");
    let n = text.len();
    ring.append(&bytes[..n]);
}

/// Capture thread only: every 30th sampled game flip, so a change of clocks is noticed.
fn read_clocks() {
    if CLOCK_READS.fetch_add(1, Ordering::Relaxed) % 30 != 0 {
        return;
    }
    // Safe: plain system calls without arguments.
    let now = unsafe {
        [
            crate::sys::scePowerGetArmClockFrequency(),
            crate::sys::scePowerGetGpuClockFrequency(),
            crate::sys::scePowerGetBusClockFrequency(),
        ]
    };
    for ([low, high], mhz) in CLOCKS.iter().zip(now) {
        low.fetch_min(mhz.max(0) as u32, Ordering::Relaxed);
        high.fetch_max(mhz.max(0) as u32, Ordering::Relaxed);
    }
}

/// Capture thread only, for every observed game flip, regardless of recording.
pub fn game(now: u64, psp_time: u32, frame: u32) {
    if now == 0 || now <= LAST_NOW.swap(now, Ordering::Relaxed) {
        failed();
    }
    if START
        .compare_exchange(0, now, Ordering::AcqRel, Ordering::Acquire)
        .is_ok()
    {
        LAST_GAME.store(psp_time, Ordering::Relaxed);
        GAME_TIME.store(psp_time as u64, Ordering::Relaxed);
    } else {
        let last = LAST_GAME.swap(psp_time, Ordering::Relaxed);
        let delta = psp_time.wrapping_sub(last);
        if delta == 0 || delta >= 1 << 31 {
            CLOCK_ERROR.store(1, Ordering::Relaxed);
        } else {
            GAME_TIME.fetch_add(delta as u64, Ordering::Relaxed);
        }
    }
    if FLIPS.fetch_add(1, Ordering::Relaxed) % 30 == 0 {
        // Nobody presses a button during a recording, and an idle console suspends the game.
        // Safe: a plain system call; 0 resets the idle timers.
        unsafe { crate::sys::sceKernelPowerTick(0) };
    }
    if sampling(now) {
        read_clocks();
        append(&GAME, "game", GAME_TIME.load(Ordering::Relaxed), frame);
    }
}

/// Capture producer only: already computed upstream timings, no extra timer reads.
pub fn capture(now: u64, frame: u32, values: [u64; 6]) {
    if sampling(now) {
        for (name, value) in [
            "capture_cpu",
            "capture_run",
            "capture_copy",
            "stream_wait",
            "recorder_busy",
            "copy_bytes",
        ]
        .into_iter()
        .zip(values)
        {
            append(&STAGES, name, value, frame);
        }
    }
}

/// Display thread only, BEFORE queue submission (callback can run before return).
pub fn queue(buffer: u32, now: u64, frame: u32, native: bool) {
    let head = HEAD.load(Ordering::Relaxed);
    if head.wrapping_sub(TAIL.load(Ordering::Acquire)) >= 16 {
        failed();
        return;
    }
    let s = &SLOTS[head as usize % 16];
    s.buffer.store(buffer, Ordering::Relaxed);
    s.frame.store(frame, Ordering::Relaxed);
    s.native.store(native as u32, Ordering::Relaxed);
    s.time.store(now, Ordering::Relaxed);
    HEAD.store(head.wrapping_add(1), Ordering::Release);
}

pub fn failed() {
    CLOCK_ERROR.store(1, Ordering::Relaxed);
}

unsafe fn write_all(fd: i32, mut bytes: &[u8]) -> bool {
    while !bytes.is_empty() {
        let n = crate::sys::sceIoWrite(fd, bytes.as_ptr() as *const _, bytes.len() as u32);
        if n <= 0 || n as usize > bytes.len() {
            return false;
        }
        bytes = &bytes[n as usize..];
    }
    true
}

/// GXM callback only, after successful sceDisplaySetFrameBuf (not photon time).
pub fn presented(buffer: u32, now: u64) {
    let tail = TAIL.load(Ordering::Relaxed);
    if tail == HEAD.load(Ordering::Acquire) {
        if START.load(Ordering::Acquire) != 0 {
            failed();
        }
        return;
    }
    let s = &SLOTS[tail as usize % 16];
    let (expected, frame, native, queued) = (
        s.buffer.load(Ordering::Relaxed),
        s.frame.load(Ordering::Relaxed),
        s.native.load(Ordering::Relaxed) != 0,
        s.time.load(Ordering::Relaxed),
    );
    TAIL.store(tail.wrapping_add(1), Ordering::Release);
    if expected != buffer || now < queued {
        failed();
        return;
    }
    if !sampling(now) {
        return;
    }
    let kind = if !native {
        "fallback"
    } else {
        let same = HAVE_NATIVE.load(Ordering::Relaxed) != 0
            && LAST_NATIVE.load(Ordering::Relaxed) == frame;
        LAST_NATIVE.store(frame, Ordering::Relaxed);
        HAVE_NATIVE.store(1, Ordering::Relaxed);
        if same {
            "repeat"
        } else {
            "native"
        }
    };
    append(&DISPLAY, kind, now, frame);
    append(&DISPLAY, "queue_latency", now - queued, frame);
}

/// Existing low-priority log writer only. No storage I/O during warmup/sampling.
/// Called on its existing wakeups; no new thread, sockets, or runtime dependency.
pub fn save(now: u64) {
    let start = START.load(Ordering::Acquire);
    if start == 0
        || now < start + WARMUP_US + SAMPLE_US + 1_000_000
        || SAVED.swap(1, Ordering::AcqRel) != 0
    {
        return;
    }
    // Missing in-window callbacks invalidate completeness, without guessing a drop count.
    let tail = TAIL.load(Ordering::Acquire);
    let head = HEAD.load(Ordering::Acquire);
    for i in 0..head.wrapping_sub(tail).min(16) {
        if sampling(
            SLOTS[tail.wrapping_add(i) as usize % 16]
                .time
                .load(Ordering::Relaxed),
        ) {
            failed();
        }
    }
    // Safe: a fixed NUL-terminated path; writer thread only, after sampling.
    unsafe {
        let fd = crate::sys::sceIoOpen(
            b"ux0:data/nativeres/bench.tsv\0".as_ptr(),
            crate::sys::SCE_O_WRONLY | crate::sys::SCE_O_CREAT | crate::sys::SCE_O_TRUNC,
            0o666,
        );
        if fd < 0 {
            crate::user_log::line(format_args!("bench: output open failed {}", fd));
            return;
        }
        let mut failed = false;
        for (name, [low, high]) in ["cpu_mhz", "gpu_mhz", "bus_mhz"].iter().zip(&CLOCKS) {
            let mut bytes = [0u8; 48];
            let mut text = TextBuffer::new(&mut bytes);
            let (low, high) = (low.load(Ordering::Relaxed), high.load(Ordering::Relaxed));
            let _ = writeln!(text, "env\t{name}\t{low}\t{high}");
            let n = text.len();
            failed |= !write_all(fd, &bytes[..n]);
        }
        failed |= !drain(fd, &GAME);
        failed |= !drain(fd, &STAGES);
        failed |= !drain(fd, &DISPLAY);
        let lost = GAME.dropped() as u64 + DISPLAY.dropped() as u64 + STAGES.dropped() as u64;
        if failed || lost != 0 || CLOCK_ERROR.load(Ordering::Relaxed) != 0 {
            // Deliberately rejected by ge-bench, even if preceding rows were readable.
            let error = b"gb1\terror\t0\t0\n";
            failed |= !write_all(fd, error);
        } else {
            let end = b"gb1\tend\t0\t0\n";
            failed |= !write_all(fd, end);
        }
        crate::sys::sceIoClose(fd);
        crate::user_log::line(format_args!(
            "bench: saved, failed={}, lost_bytes={}, clock_error={}",
            failed,
            lost,
            CLOCK_ERROR.load(Ordering::Relaxed)
        ));
    }
}

unsafe fn drain<const N: usize>(fd: i32, ring: &LogRing<N>) -> bool {
    loop {
        let bytes = ring.pending();
        if bytes.is_empty() {
            return true;
        }
        let written = crate::sys::sceIoWrite(fd, bytes.as_ptr() as *const _, bytes.len() as u32);
        if written <= 0 || written as usize > bytes.len() {
            return false;
        }
        ring.consume(written as usize);
    }
}
