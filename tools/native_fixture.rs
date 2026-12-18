// SPDX-License-Identifier: GPL-3.0-or-later
// Adapted from NativeRes core/src/bench.rs::tests::one_rectangle_dump,
// revision 5c03e693327a610ec3e5d043643c4cb1ef32e53b (GPL-3.0-or-later).
// Modification: standalone generator using the existing dump writer and snapshot code.
// No game data. This fixture measures a single synthetic 2D rectangle only.
use nativeres_core::{
    block_cache::BLOCK_SIZE,
    capture::Capture,
    command::op,
    dump::{Header, HEADER_BYTES},
    snapshot::Writer,
};
fn generate(mode: &str) -> Vec<u8> {
    let command = |op: u8, data: u32| ((op as u32) << 24) | data;
    let mut block = vec![0u8; 16 * BLOCK_SIZE as usize];
    let mut words = vec![
        command(op::BASE, 0x08_0000),
        command(op::VERTEX_TYPE, (1 << 23) | 2 | (7 << 2) | (2 << 7)),
        command(0x9c, 0), // framebuffer at PSP VRAM base
        command(0x9d, 512),
        command(0xd2, 3), // RGBA8888
        command(0x16, (271 << 10) | 479),
        command(0xd4, 0),
        command(0xd5, (271 << 10) | 479),
    ];
    if matches!(mode, "textured" | "repeated" | "changing" | "many-draws") {
        words.extend([
            command(0xa0, 0x90_2000),
            command(0xa8, 0x08_0008),
            command(0xb8, 0x0303),
            command(0xc3, 3),
            command(0xc9, 0x103),
            command(0x1e, 1),
        ]);
    }
    let draws = match mode {
        "repeated" | "changing" => 8,
        "many-draws" => 256,
        _ => 1,
    };
    for i in 0..draws {
        if mode == "changing" {
            words.extend([command(0xa0, 0x90_2000 + (i % 2) * 256), command(0xcb, 0)]);
        }
        words.extend([
            command(op::VERTEX_ADDRESS, 0x90_1800),
            command(op::PRIM, (6 << 16) | 2),
        ]);
    }
    words.extend([command(op::FINISH, 0), command(op::END, 0)]);
    for (i, w) in words.iter().enumerate() {
        block[i * 4..i * 4 + 4].copy_from_slice(&w.to_le_bytes());
    }
    let vertices: [u32; 8] = [
        0,
        0xFFFF_FFFF,
        0,
        0,
        (16 << 16) | 16,
        0xFFFF_FFFF,
        (16 << 16) | 16,
        0,
    ];
    for (i, w) in vertices.iter().enumerate() {
        block[0x1800 + i * 4..0x1804 + i * 4].copy_from_slice(&w.to_le_bytes());
    }
    for i in 0..128u32 {
        let pixel = if i < 64 { 0xff00ff00u32 } else { 0xff0000ffu32 };
        let at = 0x2000 + i as usize * 4;
        block[at..at + 4].copy_from_slice(&pixel.to_le_bytes());
    }
    // Same list enqueued twice exercises multiple display lists, without another parser.
    let mut events: Vec<[u32; 5]> = vec![[1, 0x0890_0000, 0, 0, 0]];
    if mode == "multiple-lists" {
        events.push([1, 0x0890_0000, 0, 0, 0]);
    }
    events.push([4, 0x0400_0000, 512, 3, 0]);
    let mut snapshot = vec![0u8; 4096];
    let mut writer = Writer::new(&mut snapshot);
    Capture::new().save_state(&mut writer);
    let len = writer.len();
    snapshot.truncate(len);
    let header = Header {
        snapshot_bytes: len as u32,
        event_count: events.len() as u32,
        block_count: 17,
        block_size: BLOCK_SIZE,
    };
    let mut bytes = vec![0u8; HEADER_BYTES];
    header.write((&mut bytes[..]).try_into().unwrap());
    bytes.extend_from_slice(&snapshot);
    for w in events.iter().flatten() {
        bytes.extend_from_slice(&w.to_le_bytes());
    }
    bytes.extend_from_slice(&0x0A00_0000u32.to_le_bytes());
    bytes.extend_from_slice(&vec![0xEE; BLOCK_SIZE as usize]);
    for (i, chunk) in block.chunks_exact(BLOCK_SIZE as usize).enumerate() {
        bytes.extend_from_slice(&(0x0890_0000u32 + i as u32 * BLOCK_SIZE).to_le_bytes());
        bytes.extend_from_slice(chunk);
    }
    // An explicitly synthetic black reference enables upstream's regression runner.
    // Its diff is a stable baseline, NOT an assertion that the drawn image is black.
    bytes.extend_from_slice(&nativeres_core::dump::ORIGINAL_MAGIC);
    for n in [480u32, 272, 480] {
        bytes.extend_from_slice(&n.to_le_bytes());
    }
    bytes.resize(bytes.len() + 480 * 272 * 4, 0);
    bytes
}

fn main() {
    let out = std::path::PathBuf::from(std::env::args_os().nth(1).expect("output path"));
    if std::env::args().nth(2).as_deref() == Some("suite") {
        std::fs::create_dir_all(&out).unwrap();
        for mode in [
            "rectangle",
            "multiple-lists",
            "textured",
            "repeated",
            "changing",
            "many-draws",
        ] {
            std::fs::write(out.join(format!("{mode}.bin")), generate(mode)).unwrap();
        }
    } else {
        std::fs::write(out, generate("rectangle")).unwrap();
    }
}
