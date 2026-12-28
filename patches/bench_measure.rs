// SPDX-License-Identifier: GPL-3.0-or-later
//! Optional finite measurement session. One existing SPSC ring per producer.
//! Copy to vita/src/bench_measure.rs after applying nativeres-measure.patch.
use core::fmt::Write;
use core::sync::atomic::{AtomicU32, AtomicU64, Ordering};
use nativeres_core::{log_ring::LogRing, report::TextBuffer};

/// Window of the recording that starts by itself with the first flip.
static WARMUP_US: AtomicU32 = AtomicU32::new(30_000_000);
static SAMPLE_US: AtomicU32 = AtomicU32::new(30_000_000);
static START: AtomicU64 = AtomicU64::new(0);
/// A start that is never reached: nothing is sampled while the recorder is being armed.
const NEVER: u64 = u64::MAX / 2;
/// The last obeyed request, only for the writer thread.
static ARMED: [AtomicU32; 4] = [const { AtomicU32::new(0) }; 4];
/// Bytes lost before the current recording.
static LOST_BEFORE: AtomicU32 = AtomicU32::new(0);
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
    let first = start + WARMUP_US.load(Ordering::Relaxed) as u64;
    start != 0 && now >= first && now < first + SAMPLE_US.load(Ordering::Relaxed) as u64
}

/// When the current recording is over, with a second for late callbacks. 0 before the first flip.
fn over() -> u64 {
    match START.load(Ordering::Acquire) {
        0 => 0,
        start => {
            start
                + WARMUP_US.load(Ordering::Relaxed) as u64
                + SAMPLE_US.load(Ordering::Relaxed) as u64
                + 1_000_000
        }
    }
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
        // The same flip on the Vita's clock. The smallest difference in a recording aligns the two clocks.
        append(&GAME, "seen", now, frame);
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
    let recording = SAVED.load(Ordering::Acquire) == 0;
    // A request may replace the recording that starts by itself, but never one that was asked for.
    let asked = START.load(Ordering::Acquire) != 0
        && ARMED.iter().any(|word| word.load(Ordering::Relaxed) != 0);
    if !(recording && asked) && arm(now) {
        return;
    }
    let over = over();
    if over == 0 || now < over || SAVED.swap(1, Ordering::AcqRel) != 0 {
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
        let lost = dropped().wrapping_sub(LOST_BEFORE.load(Ordering::Relaxed));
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

fn dropped() -> u32 {
    GAME.dropped()
        .wrapping_add(DISPLAY.dropped())
        .wrapping_add(STAGES.dropped())
}

fn discard<const N: usize>(ring: &LogRing<N>) {
    loop {
        let length = ring.pending().len();
        if length == 0 {
            return;
        }
        ring.consume(length);
    }
}

/// Writer thread only. `bench.arm` holds "TOKEN WARMUP SAMPLE\n": 16 hexadecimal digits and two
/// five-digit times in milliseconds. A new token discards what was recorded and starts again now.
/// The output file then says "armed" until the recording replaces it.
fn arm(now: u64) -> bool {
    let mut bytes = [0u8; 32];
    // Safe: fixed NUL-terminated paths and a buffer of the given size.
    let read = unsafe {
        let fd = crate::sys::sceIoOpen(
            b"ux0:data/nativeres/bench.arm\0".as_ptr(),
            crate::sys::SCE_O_RDONLY,
            0,
        );
        if fd < 0 {
            return false;
        }
        let read = crate::sys::sceIoRead(fd, bytes.as_mut_ptr() as *mut _, bytes.len() as u32);
        crate::sys::sceIoClose(fd);
        read
    };
    let Some((token, warmup, sample)) = (read == 29).then(|| parse(&bytes)).flatten() else {
        return false;
    };
    if ARMED
        .iter()
        .zip(token)
        .all(|(old, new)| old.load(Ordering::Relaxed) == new)
    {
        return false;
    }
    // Producers stop first; they are lock-free, so one record in progress can still arrive below.
    START.store(NEVER, Ordering::Release);
    for (old, new) in ARMED.iter().zip(token) {
        old.store(new, Ordering::Relaxed);
    }
    let fd = unsafe {
        crate::sys::sceIoOpen(
            b"ux0:data/nativeres/bench.tsv\0".as_ptr(),
            crate::sys::SCE_O_WRONLY | crate::sys::SCE_O_CREAT | crate::sys::SCE_O_TRUNC,
            0o666,
        )
    };
    let acknowledged = fd >= 0
        && unsafe {
            write_all(fd, b"armed\t") && write_all(fd, &bytes[..16]) && write_all(fd, b"\n")
        };
    if fd >= 0 {
        unsafe { crate::sys::sceIoClose(fd) };
    }
    discard(&GAME);
    discard(&STAGES);
    discard(&DISPLAY);
    LOST_BEFORE.store(dropped(), Ordering::Relaxed);
    for [low, high] in &CLOCKS {
        low.store(u32::MAX, Ordering::Relaxed);
        high.store(0, Ordering::Relaxed);
    }
    CLOCK_READS.store(0, Ordering::Relaxed);
    HAVE_NATIVE.store(0, Ordering::Relaxed);
    CLOCK_ERROR.store(!acknowledged as u32, Ordering::Relaxed);
    WARMUP_US.store(warmup * 1000, Ordering::Relaxed);
    SAMPLE_US.store(sample * 1000, Ordering::Relaxed);
    SAVED.store(0, Ordering::Release);
    // From before the acknowledgement: the PC counts from the last time it saw none.
    START.store(now, Ordering::Release);
    true
}

fn parse(bytes: &[u8]) -> Option<([u32; 4], u32, u32)> {
    let number =
        |text: &[u8], radix| u32::from_str_radix(core::str::from_utf8(text).ok()?, radix).ok();
    if bytes[16] != b' ' || bytes[22] != b' ' || bytes[28] != b'\n' {
        return None;
    }
    let mut token = [0; 4];
    for (word, text) in token.iter_mut().zip(bytes[..16].chunks(4)) {
        *word = number(text, 16)?;
    }
    let (warmup, sample) = (number(&bytes[17..22], 10)?, number(&bytes[23..28], 10)?);
    (token != [0; 4] && (1..=60_000).contains(&sample)).then_some((token, warmup, sample))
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
