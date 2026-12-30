# KZODG inside a game, build ff54a5d (fifth run, Adrenaline 8.1.0)

Roland approved it: "You may run further KZODG builds with gebench-guard in God of War and Need for Speed until 3 January." (30 December, 15:30). Reads the games only; writes no game file and no save.

What it does: follows the game's drawing commands, draws each frame at 960x544 and shows it. The PSP's chip still draws everything, and its own picture is shown whenever ours is missing or the plugin gives up.

## Files on the Vita
| From here | To | Who puts it there |
|---|---|---|
| kzodg-ff54a5d.suprx | ur0:tai/kzodg.suprx | you, by FTP |
| (inside the suprx) | MS/seplugins/nativeres.prx | the plugin itself, at Adrenaline's start |
| (inside the suprx) | one line in MS/seplugins/plugins.txt | the plugin itself, if it is missing |
| | ux0:data/nativeres/log.txt (start, at most 2 KB) | the plugin |
| | ux0:data/nativeres/kzodg.txt (numbers, four lines every 5 s, later every 30 s) | the plugin |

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

## New since f105b3e
- God of War's sky: a live picture now starts from the right depth. The emulator's menu sky is 84,70,65 (stock on the Vita 85,64,56; f105b3e 41,19,5). To confirm in the menu and beach views.
- God of War's glow with stored alpha is drawn: `skipped` should be 0.
- Fewer scene changes for the GPU: side pictures that need nothing of the main one are drawn first, and depth is loaded only for draws that test it. Pictures in the emulator are bit for bit the same.
- When the texture store is full it is emptied and the same picture drawn: `forgot` still rises in films, but no picture should be missing for it.
- Our two CPU threads run just below Adrenaline's display thread, on cores 0 to 2 (before: same priority, fixed on cores 1 and 2).

## New numbers in kzodg.txt
- Second line, end: `mains` (times the main picture was begun again or after others), `deep` (of those, with depth loaded), `us_gpu` (GPU time of the last picture, polled every 0.5 ms), `behind` (since the start: display turns without a new picture because the GPU was not done).
- Fourth line, `cpu ms`: real CPU time in the interval of capture, group, cull, draw, display and report threads, then each core's idle time (cores 0 to 3). Compare with ms= of the first line.

## Wanted from the run
Both games as before. Is the sky right, skipped 0? Then the `cpu ms` lines, us_gpu, behind, mains, deep for the walking and race records, next to group, cull, issue and shown.

## Checked before
Host tests; recorded frames in Vita3K (God of War, menu, race, two garage pictures, 40 of other games with the depth and glow changes, 10 of them again with the final scene order, unchanged by it). Four of the 40 differ a lot from their reference because of their glow; looked at three of them, they look plausible. Not checked: the new numbers and the thread change on a Vita.
