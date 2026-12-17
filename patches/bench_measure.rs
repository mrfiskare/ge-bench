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
static LAST_GAME: AtomicU32 = AtomicU32::new(0);
static GAME_TIME: AtomicU64 = AtomicU64::new(0);
static LAST_NATIVE: AtomicU32 = AtomicU32::new(0);
static HAVE_NATIVE: AtomicU32 = AtomicU32::new(0);
static SAVED: AtomicU32 = AtomicU32::new(0);
static CLOCK_ERROR: AtomicU32 = AtomicU32::new(0);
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

fn append(ring: &LogRing<{ 256 * 1024 }>, kind: &str, time: u64, id: u32) {
    let mut bytes = [0u8; 80];
    let mut text = TextBuffer::new(&mut bytes);
    let _ = writeln!(text, "gb1\t{kind}\t{time}\t{id}");
    let n = text.len();
    ring.append(&bytes[..n]);
}

/// Capture thread only, for every observed game flip, regardless of recording.
pub fn game(now: u64, psp_time: u32, frame: u32) {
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
    if sampling(now) {
        append(&GAME, "game", GAME_TIME.load(Ordering::Relaxed), frame);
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
        for ring in [&GAME, &DISPLAY] {
            loop {
                let bytes = ring.pending();
                if bytes.is_empty() {
                    break;
                }
                let written =
                    crate::sys::sceIoWrite(fd, bytes.as_ptr() as *const _, bytes.len() as u32);
                if written <= 0 || written as usize > bytes.len() {
                    failed = true;
                    break;
                }
                ring.consume(written as usize);
            }
        }
        let lost = GAME.dropped() + DISPLAY.dropped();
        if failed || lost != 0 || CLOCK_ERROR.load(Ordering::Relaxed) != 0 {
            // Deliberately rejected by ge-bench, even if preceding rows were readable.
            let error = b"gb1\terror\t0\t0\n";
            write_all(fd, error);
        } else {
            let end = b"gb1\tend\t0\t0\n";
            write_all(fd, end);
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
