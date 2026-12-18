#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of tools/bench.py against a simulated Vita. They need no device, emulator or SDK."""
import contextlib
import io
from pathlib import Path
import struct
import tempfile
import unittest

import bench

TAI = b"*KERNEL\nur0:tai/some.skprx\n*main\nur0:tai/other.suprx\n"


class FakeVita:
    """The few vitactl operations a session uses, on a dictionary. Can fail at any change."""

    def __init__(self, files, fail_at=None):
        self.files, self.fail_at, self.changes = dict(files), fail_at, 0

    def __call__(self, command, *args, check=True, live=False):
        args = [str(a) for a in args]
        if command in ("upload", "delete"):
            self.changes += 1
            if self.changes == self.fail_at:
                raise bench.Failure("connection lost")
            path = args[1] if command == "upload" else args[0]
            assert live, path
            if command == "upload":
                self.files[path] = Path(args[0]).read_bytes()
            else:
                self.files.pop(path, None)
        elif command == "ls":
            names = {p[len(args[0]) + 1:].split("/")[0] for p in self.files if p.startswith(args[0] + "/")}
            return {"ok": True, "entries": [{"name": n, "size": 0} for n in names]}
        elif command == "download":
            if args[0] not in self.files:
                return {"ok": False, "exit_code": 1, "error": "not there"}
            Path(args[1]).write_bytes(self.files[args[0]])
        return {"ok": True, "exit_code": 0}


class Session(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        local = Path(folder.name)
        for name in ("plugin.suprx", "EBOOT.PBP", "gebench_boot.prx"):
            (local / name).write_bytes(name.encode())
        saved = {n: getattr(bench, n) for n in ("LOCAL", "SESSION", "DEVICE", "PLUGIN", "vita", "vita_env")}
        self.addCleanup(lambda: [setattr(bench, n, v) for n, v in saved.items()])
        bench.LOCAL, bench.SESSION = local, local / "session.json"
        bench.DEVICE, bench.PLUGIN = local, local / "plugin.suprx"
        bench.vita_env = lambda reload=False: {}

    def use(self, files, fail_at=None):
        bench.vita = FakeVita(files, fail_at)
        return bench.vita

    def restore(self):
        with contextlib.redirect_stdout(io.StringIO()):
            bench.restore()

    def test_restores_after_an_interruption_at_any_step(self):
        for extra in ({}, {f"{bench.PLUGINS}/plugins.txt": b"game, ms0:/seplugins/a.prx, on\r\n"}):
            before = {bench.TAI: TAI, f"{bench.PLUGINS}/a.prx": b"a", **extra}
            vita = self.use(before)
            bench.install_live(bench.vita_env)
            steps = vita.changes
            self.assertIn(bench.TAI_BLOCK.encode(), vita.files[bench.TAI])
            vita.files[f"{bench.PLUGINS}/nativeres.prx"] = b"written by NativeRes"
            vita.files[bench.RECORDING] = b"gb1"
            self.restore()
            self.assertEqual(vita.files, before)
            for step in range(1, steps + 1):
                vita = self.use(before, step)
                with self.assertRaises(bench.Failure):
                    bench.install_live(bench.vita_env)
                self.restore()
                self.assertEqual(vita.files, before, f"step {step}")

    def test_restore_can_be_repeated_and_keeps_later_edits(self):
        vita = self.use({bench.TAI: TAI})
        bench.install_live(bench.vita_env)
        vita.files[bench.TAI] += b"*NEW00001\nur0:tai/new.suprx\n"
        vita.fail_at = vita.changes + 2
        with self.assertRaises(bench.Failure):
            self.restore()
        self.assertTrue(bench.SESSION.is_file())
        self.restore()
        self.assertFalse(bench.SESSION.is_file())
        self.assertEqual(vita.files, {bench.TAI: TAI + b"*NEW00001\nur0:tai/new.suprx\n"})

    def test_refuses_a_console_that_is_already_set_up(self):
        for extra in ({bench.TAI: TAI + b"ur0:tai/adrenaline-native-res.suprx\n"}, {"ux0:tai/config.txt": b""},
                      {f"{bench.PLUGINS}/EPIplugins.txt": b""}, {f"{bench.PLUGINS}/nativeres.prx": b""},
                      {"ux0:data/nativeres/config.txt": b""}):
            files = {bench.TAI: TAI, **extra}
            vita = self.use(files)
            with self.assertRaises(bench.Failure):
                bench.install_live(bench.vita_env)
            self.assertEqual((vita.files, vita.changes), (files, 0))
            self.assertFalse(bench.SESSION.is_file())


class Firmware(unittest.TestCase):
    def test_version_comes_from_the_module_header(self):
        data = bytearray(0x98)
        data[:4] = b"SCE\0"
        struct.pack_into("<Q", data, 0x38, 0x80)
        struct.pack_into("<Q", data, 0x90, 0x365 << 32)
        self.assertEqual(bench.firmware_version(bytes(data)), "3.65")
        for bad in (b"", b"SCE\0", bytes(data[:0x90]), bytes(0x98)):
            with self.assertRaises(bench.Failure):
                bench.firmware_version(bad)


if __name__ == "__main__":
    unittest.main()
