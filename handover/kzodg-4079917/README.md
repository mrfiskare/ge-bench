# KZODG inside a game, build 4079917 (sixth run, Adrenaline 8.1.0)

Roland approved it: "You may run further KZODG builds with gebench-guard in God of War and Need for Speed until 3 January." (30 December, 15:30). Reads the games only; writes no game file and no save.

What it does: follows the game's drawing commands, draws each frame at 960x544 and shows it. The PSP's chip still draws everything, and its own picture is shown whenever ours is missing or the plugin gives up.

## Files on the Vita
| From here | To | Who puts it there |
|---|---|---|
| kzodg-4079917.suprx | ur0:tai/kzodg.suprx | you, by FTP |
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

## New since ff54a5d
- Fewer GPU scenes in God of War (its five shadow passes share one), side scenes cover only the area they use. Pictures in the emulator are bit for bit the same.
- The GPU's crossbar clock (its way to memory) is put back to 166 MHz if it is lower: Adrenaline 8.1.0 asks for 166 at its start, but 111 was measured inside games before. Checked every 5 s, the value before is logged.

## New line in kzodg.txt, the fifth
`gpu scenes (pass:us)`: one picture every few seconds, the GPU's time for each scene in order. 0 is the main picture, others 1 + the number of the side picture. The first counts from when we begin to give it the picture, and includes waiting for that. Then `alphas` (full-screen draws that write the stored alpha) and the clocks cpu, gpu, bus, xbar as found, before any correction.

## Checked before
Host tests; God of War, race and a garage picture in Vita3K. The scene times are only tried in the emulator, whose times mean nothing.
