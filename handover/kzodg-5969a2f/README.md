# KZODG inside a game, build 5969a2f (second run)

Roland approved it with "Into a real game", 30 December, 13:29. Reads the games only; writes no game file and no save.

What it does: follows the game's drawing commands, draws each frame at 960x544 and shows it. The PSP's chip still draws everything, and its own picture is shown whenever ours is missing or the plugin gives up.

## Files on the Vita
| From here | To | Who puts it there |
|---|---|---|
| kzodg-5969a2f.suprx | ur0:tai/kzodg.suprx | you, by FTP |
| (inside the suprx) | MS/seplugins/nativeres.prx | the plugin itself, at Adrenaline's start |
| (inside the suprx) | one line in MS/seplugins/plugins.txt | the plugin itself, if it is missing |
| | ux0:data/nativeres/log.txt (start, at most 2 KB) | the plugin |
| | ux0:data/nativeres/kzodg.txt (numbers, two lines every 5 s, later every 30 s) | the plugin |

MS is the Memory Stick folder, normally ux0:pspemu. Keep copies of plugins.txt and ur0:tai/config.txt on the card first.

ur0:tai/config.txt, under `*PSPEMUCFW`: `ur0:tai/kzodg.suprx`. No other NativeRes suprx may be active there.

After changing config.txt taiHEN has to read it again (taiReloadConfig, by the helper app) or the Vita be restarted. Then start Adrenaline.

## Switching it off without the console's menus
Delete ur0:tai/kzodg.suprx and start Adrenaline again. Removing only its line needs taiHEN's config read again. A milder way: ux0:data/nativeres/config.txt with `startskip=` (see core's start_skip).

## Cleaning up
Remove the suprx, its line, seplugins/nativeres.prx, its line in plugins.txt (put the copy back), and the folder ux0:data/nativeres if it wasn't there before.

## Known
- God of War: shadows on the ground come out as colored stripes. The game's shadow pictures are overwritten in video memory before the frame ends.
- Adrenaline's settings get an entry "NativeRes Options", in memory only.
- It keeps the processor at 444 MHz.
- Needs about 38 MB. If less than 4 MB of main memory would be left it doesn't draw, and says so in log.txt (rc fffffffe).

## New since f811be5
- Why f811be5 got no frames (read from the source, not proven on the Vita): the nightly eb8fe66 hooks sceGe_user and sceDisplaySetFrameBuf itself (cef/core/pentazemin/src/ge_bridge.c, since b5b0252), so systemctrl's search by address found nothing. Adrenaline 8.1.0 and 8.0.2 don't have that. This build takes either: the kernel's own entry, or it hooks in front of the earlier hook and calls that next.
- kzodg.txt has two lines each time, every 5 s for the first 40, then every 30 s, also without frames.
  - First: ms since the line before; frames (the game's), drawn, shown, dropped since then; times in microseconds; us_age is the time from the game's flip until our picture went to the GPU.
  - `link`: the ring's header, what was read and lost, the PSP plugin's hooks (bits 0 to 7: enqueue, enqueue head, stall, flip, draw sync, list sync, save context, restore context; `found` ff, and `direct` plus `chained` ff is right; on 8.1.0 `direct` should be ff), and events by type 0 to 9.

## Checked before
Recorded frames played through it as a game sends them, in Vita3K. 899 tests of the shared code. Adrenaline 8.1.0 by reading its source: nothing else hooks these system calls, the settings struct is the same, the display loop makes the calls we hook, and nothing uses 0x0BCDF000 to 0x0BCDFFFF.
