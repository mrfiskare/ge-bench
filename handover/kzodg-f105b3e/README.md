# KZODG inside a game, build f105b3e (fourth run, Adrenaline 8.1.0)

Roland approved it: "You may run further KZODG builds with gebench-guard in God of War and Need for Speed until 3 January." (30 December, 15:30). Reads the games only; writes no game file and no save.

What it does: follows the game's drawing commands, draws each frame at 960x544 and shows it. The PSP's chip still draws everything, and its own picture is shown whenever ours is missing or the plugin gives up.

## Files on the Vita
| From here | To | Who puts it there |
|---|---|---|
| kzodg-f105b3e.suprx | ur0:tai/kzodg.suprx | you, by FTP |
| (inside the suprx) | MS/seplugins/nativeres.prx | the plugin itself, at Adrenaline's start |
| (inside the suprx) | one line in MS/seplugins/plugins.txt | the plugin itself, if it is missing |
| | ux0:data/nativeres/log.txt (start, at most 2 KB) | the plugin |
| | ux0:data/nativeres/kzodg.txt (numbers, three lines every 5 s, later every 30 s) | the plugin |

MS is the Memory Stick folder, normally ux0:pspemu. Keep copies of plugins.txt and ur0:tai/config.txt on the card first.

ur0:tai/config.txt, under `*PSPEMUCFW`: `ur0:tai/kzodg.suprx`. No other NativeRes suprx may be active there.

After changing config.txt taiHEN has to read it again (taiReloadConfig, by the helper app) or the Vita be restarted. Then start Adrenaline.

## Switching it off without the console's menus
Delete ur0:tai/kzodg.suprx and start Adrenaline again. Removing only its line needs taiHEN's config read again. A milder way: ux0:data/nativeres/config.txt with `startskip=` (see core's start_skip).

## Cleaning up
Remove the suprx, its line, seplugins/nativeres.prx, its line in plugins.txt (put the copy back), and the folder ux0:data/nativeres if it wasn't there before.

## Known
- God of War's glow is a little weaker than the PSP's: the part that depends on the picture's stored alpha is left out.
- Adrenaline's settings get an entry "NativeRes Options", in memory only.
- It keeps the processor at 444 MHz.
- Needs about 42 MB. If less than 4 MB of main memory would be left it doesn't draw, and says so in log.txt (rc fffffffe).

## New since b82b8ad
- Shadow and glow pictures the game draws beside the main one are drawn by us, up to three at a time, each 512x272. This should end the noise, dark half and blobs in God of War, and the stuck lights, missing lamp glows and too bright rear in Need for Speed.
- kzodg.txt, end of the third line: `passes` (such pictures in the last frame; God of War's level about 13, the race about 4) and `texels` (bytes of kept textures).
- The texture store is 7.6 MB instead of 10, so `forgot` may go up faster.

## Checked before
Recorded frames as a game sends them, in Vita3K: God of War's far-off pixels 71,244 before, 3,177 now (the best replay has 2,767), the race 5,576 (replay 4,889), two garage pictures as before. Of 40 recordings of other games 11 look worse than their replay, not looked at yet. Not checked: that the Vita's GPU does several small scenes in a frame as the emulator does.
