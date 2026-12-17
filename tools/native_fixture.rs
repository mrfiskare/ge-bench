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
fn main() {
    let command = |op: u8, data: u32| ((op as u32) << 24) | data;
    let mut block = vec![0u8; BLOCK_SIZE as usize];
    let words = [
        command(op::BASE, 0x08_0000),
        command(op::VERTEX_TYPE, (1 << 23) | 2 | (7 << 2) | (2 << 7)),
        command(op::VERTEX_ADDRESS, 0x90_0100),
        command(op::PRIM, (6 << 16) | 2),
        command(op::FINISH, 0),
        command(op::END, 0),
    ];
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
        block[0x100 + i * 4..0x104 + i * 4].copy_from_slice(&w.to_le_bytes());
    }
    let mut snapshot = vec![0u8; 4096];
    let mut writer = Writer::new(&mut snapshot);
    Capture::new().save_state(&mut writer);
    let len = writer.len();
    snapshot.truncate(len);
    let header = Header {
        snapshot_bytes: len as u32,
        event_count: 2,
        block_count: 2,
        block_size: BLOCK_SIZE,
    };
    let mut bytes = vec![0u8; HEADER_BYTES];
    header.write((&mut bytes[..]).try_into().unwrap());
    bytes.extend_from_slice(&snapshot);
    let events: [[u32; 5]; 2] = [[1, 0x0890_0000, 0, 0, 0], [4, 0x0400_0000, 512, 3, 0]];
    for w in events.iter().flatten() {
        bytes.extend_from_slice(&w.to_le_bytes());
    }
    bytes.extend_from_slice(&0x0A00_0000u32.to_le_bytes());
    bytes.extend_from_slice(&vec![0xEE; BLOCK_SIZE as usize]);
    bytes.extend_from_slice(&0x0890_0000u32.to_le_bytes());
    bytes.extend_from_slice(&block);
    std::fs::write(std::env::args_os().nth(1).expect("output path"), bytes).unwrap();
}
