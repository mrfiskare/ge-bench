# KZODG inside a game, build 0b3a35c (seventh run, Adrenaline 8.1.0)

Roland approved it: "You may run further KZODG builds with gebench-guard in God of War and Need for Speed until 3 January." (30 December, 15:30). Reads the games only; writes no game file and no save.

What it does: follows the game's drawing commands, draws each frame at 960x544 and shows it. The PSP's chip still draws everything, and its own picture is shown whenever ours is missing or the plugin gives up.

## Files on the Vita
| From here | To | Who puts it there |
|---|---|---|
| kzodg-0b3a35c.suprx | ur0:tai/kzodg.suprx | you, by FTP |
| (inside the suprx) | MS/seplugins/nativeres.prx | the plugin itself, at Adrenaline's start |
| (inside the suprx) | one line in MS/seplugins/plugins.txt | the plugin itself, if it is missing |
| | ux0:data/nativeres/log.txt (start, at most 2 KB) | the plugin |
| | ux0:data/nativeres/kzodg.txt (numbers, five lines every 5 s, later every 30 s) | the plugin |

MS is the Memory Stick folder, normally ux0:pspemu. Keep copies of plugins.txt and ur0:tai/config.txt on the card first.

ur0:tai/config.txt, under `*PSPEMUCFW`: `ur0:tai/kzodg.suprx`. No other NativeRes suprx may be active there.

After changing config.txt taiHEN has to read it again (taiReloadConfig, by the helper app) or the Vita be restarted. Then start Adrenaline.

## Switching it off without the console's menus
Delete ur0:tai/kzodg.suprx and start Adrenaline again. Removing only its line needs taiHEN's config read again. A milder way: ux0:data/nativeres/config.txt with `startskip=` (see core's start_skip).

## Cleaning up
Remove the suprx, its line, seplugins/nativeres.prx, its line in plugins.txt (put the copy back), and the folder ux0:data/nativeres if it wasn't there before.

## Known
- Adrenaline's settings get an entry "NativeRes Options", in memory only.
- It keeps the processor at 444 MHz.
- Needs about 42 MB. If less than 4 MB of main memory would be left it doesn't draw, and says so in log.txt (rc fffffffe).

## New since 4079917
- Between the parts of the main picture only the stencil is kept, a quarter of the bytes, when no later draw needs the depth (God of War's case). Pictures in the emulator are bit for bit the same, but the emulator may not show a fault here: look at God of War's level closely, above all at the full-screen haze or glow, which is drawn only where the stencil says so.
- Textures that are new are stored in the GPU's own order. The replay app measured no gain.
- The fifth line, `gpu scenes`: each time now counts from when that scene was given to the GPU, or the one before was done. So the CPU's time is out of it, and the numbers are lower than 4079917's for that reason alone. Compare us_gpu, shown/s and the guard between builds, not these lines.

## Checked before
Host tests; God of War, race and a garage picture in Vita3K, bit for bit as 4079917.
