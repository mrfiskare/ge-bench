# KZODG inside a game, build f811be5 (first run)

Roland approved it with "Into a real game", 30 December, 13:29. Reads the games only; writes no game file and no save.

What it does: follows the game's drawing commands, draws each frame at 960x544 and shows it. The PSP's chip still draws everything, and its own picture is shown whenever ours is missing or the plugin gives up.

## Files on the Vita
| From here | To | Who puts it there |
|---|---|---|
| kzodg-f811be5.suprx | ur0:tai/kzodg.suprx | you, by FTP |
| (inside the suprx) | MS/seplugins/nativeres.prx | the plugin itself, at Adrenaline's start |
| (inside the suprx) | one line in MS/seplugins/plugins.txt | the plugin itself, if it is missing |
| | ux0:data/nativeres/log.txt (start, at most 2 KB) | the plugin |
| | ux0:data/nativeres/kzodg.txt (numbers, a line every 5 s, later every 30 s) | the plugin |

MS is the Memory Stick folder, normally ux0:pspemu. Keep copies of plugins.txt and ur0:tai/config.txt on the card first.

ur0:tai/config.txt, under `*PSPEMUCFW`: `ur0:tai/kzodg.suprx`. No other NativeRes suprx may be active there.

It takes effect when Adrenaline is started the next time. No Vita restart.

## Switching it off without the console's menus
Delete ur0:tai/kzodg.suprx, or its line, and start Adrenaline again. A milder way: ux0:data/nativeres/config.txt with `startskip=` (see core's start_skip).

## Cleaning up
Remove the suprx, its line, seplugins/nativeres.prx, its line in plugins.txt (put the copy back), and the folder ux0:data/nativeres if it wasn't there before.

## Known
- God of War: shadows on the ground come out as colored stripes. The game's shadow pictures are overwritten in video memory before the frame ends.
- Adrenaline's settings get an entry "NativeRes Options", in memory only.
- It keeps the processor at 444 MHz.
- Needs about 38 MB. If less than 4 MB of main memory would be left it doesn't draw, and says so in log.txt (rc fffffffe).

## Checked before
Recorded frames were played through it as a game sends them, in Vita3K: three of four come out identical to the replay app's, the fourth is God of War's floor. The hooks' imports are all in Adrenaline eb8fe66, and its settings and display loop fit by reading its source. Never run inside Adrenaline.
