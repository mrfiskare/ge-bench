# KZODG inside a game, build b82b8ad (third run, Adrenaline 8.1.0)

Roland approved it: "You may run further KZODG builds with gebench-guard in God of War and Need for Speed until 3 January." (30 December, 15:30). Reads the games only; writes no game file and no save.

What it does: follows the game's drawing commands, draws each frame at 960x544 and shows it. The PSP's chip still draws everything, and its own picture is shown whenever ours is missing or the plugin gives up.

## Files on the Vita
| From here | To | Who puts it there |
|---|---|---|
| kzodg-b82b8ad.suprx | ur0:tai/kzodg.suprx | you, by FTP |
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
- God of War: shadows on the ground come out as colored stripes. The game's shadow pictures are overwritten in video memory before the frame ends.
- Adrenaline's settings get an entry "NativeRes Options", in memory only.
- It keeps the processor at 444 MHz.
- Needs about 42 MB. If less than 4 MB of main memory would be left it doesn't draw, and says so in log.txt (rc fffffffe).

## New since 5969a2f
- Lists and models a game copies into video memory and uses there (God of War's level) are followed. Not proven on the Vita that this was the black level's cause; the log fits it.
- Context save and restore, and lists with a context.
- Vertices the game writes anew each frame are taken while it still waits.
- Textures put together from several copies (suspected cause of the noise in God of War's menu background).
- A picture with 0 draws isn't shown. When the texture store is full it is emptied, one picture is skipped (`forgot`). Ten errors in a row now pause KZODG for 5 s (`pauses`), it isn't final. More room for triangles (448K indices instead of 256K).
- kzodg.txt, third line `why`: draws left out by reason, of the last picture (no_vertices, no_texture, no_corners); of the last frame, kept (bytes taken), sources (runs drawn from where a copy came from), lost (reads of video memory nobody brought: a few at a new scene are normal, they should go to 0), full (runs without room); saves, restores, unsaved since the start; gathered (textures from several copies) and the last of those.

## Checked before
Recorded frames as a game sends them, in Vita3K: race and garage picture identical, one more with 1 to 3 pixels off. A made-up game that calls lists in video memory and overwrites its memory after each frame, on the PC. Not checked: any of the real games' lists.
