# Commercial PSP games on a physical Vita — 2026-12-21

**Partial validation.** Both games reached playable stock gameplay with assisted checkpoints. No trial measured gameplay FPS or demonstrated native rendering. The first M0 compatibility check uncovered a launch-path difference and a hang that required a hard reset. Device configuration was verified after recovery.

## Observed trials

| Profile and game | Launch path and result | Primary input / observation | Exit or recovery |
|---|---|---|---|
| Stock — God of War: Chains of Olympus | Initial dedicated launch displayed `Could not load adrenaline_kernel.skprx`; after reboot the operator reached the game through regular Adrenaline. | Injected Down highlighted Load Game; Cross opened and selected the approved save, Circle dismissed load completion. Kratos moved and stopped when the 10 s Down hold ended. Host request to release acknowledgement: **10.312 s**. | Gameplay worked; subsequent launch command brought up NFS. |
| Stock — Need for Speed: Underground Rivals | Dedicated launch reached the intro. Cross skipped it; Start was effective after the transition. Race Now → Max Spec Trial Race reached the agreed start. | Car accelerated and throttle was released; no obvious visual defect reported. 10 s Cross hold; host request to release acknowledgement: **10.273 s**. | Operator reported a console crash while exiting PSPEmu and returned to LiveArea. |
| M0 deployed — God of War, dedicated bubble | Reached the same save with operator help; the image looked PSP-resolution to the operator. Deployed files matched the M0 manifest, but the launch produced no NativeRes startup log or GB1 export. | 10 s Down hold and release acknowledged; no usable frame telemetry. | Returned to LiveArea. This run does not establish that M0 loaded or that its fallback path ran. |
| M0 loaded — regular Adrenaline | Black screen before the PSP XMB was visible. Startup log confirmed NativeRes loaded, 17 hooks were installed and the Vita renderer was ready; no `PSP side running` entry or GB1 export. | No gameplay. | Quit acknowledged but recovery helper timed out; operator had to hard-reset. The stock XMB worked after recovery. |

M0 was not tried on NFS. M2 and M3 were not deployed in this series after the hard reset. The historical M2/M3 real-game reports are separate evidence and cannot supply frame counts for these trials.

## Measurement and identity limits

- Stock used the installed Adrenaline with no NativeRes entries or benchmark modules. Read-back SHA-256: regular Adrenaline `eboot.bin` `4499dcae89f5019fdd444d2681ce4c69afb945767ed9411b8fa0bd7cc6a8ff2e`; `adrenaline_user.suprx` `60a0bcb7f328e4fdf8f4df8f29762d1b8f8b8ed665eff7a21fc7327bd2a7bf53`.
- M0 recorder-on came from `0ace4bece44b53f8e7cbb6ef4c217b5b562693ac` with the milestone instrumentation patch; read-back SUPRX SHA-256 was `dd22325aa605b535f65642f73694f62cae2571330ebeada7d7105e4db9d03a23`. The regular-Adrenaline launch log confirms the Vita plugin started; it does not identify a working PSP recorder or native game frame.
- Physical Vita firmware 3.65, VitaCompanion 1.12. The environment helper reported CPU/GPU/bus/crossbar 333/111/222/111 MHz at deployment, not measured in-game clocks. All observations were assisted, with the same intended save and race as in the portable playbooks. Timing from interactive confirmations cannot isolate loading time.
- The durations above are command brackets and include host/service overhead. There are **no frame samples**: PSP FPS, distinct native rendered and presented FPS, coverage, repeats, fallback counts/rate, frame-time percentiles and capture/render/presentation timing are unavailable. Operator observations have no representative screenshot set. Stock normally scales its PSP image; a PSP-looking image with M0 files present does not on its own establish NativeRes fallback.
- Only two verified bubble IDs were added to the private host allowlist. taiHEN, `plugins.txt`, `game.txt`, `vsh.txt` and the absence of the other checked plugin lists matched the pretrial snapshot. Temporary modules, recorder artifacts, helper app and leftover reload marker were absent after cleanup. No save or game files were intentionally written by the harness.

## Next device session

First isolate why the dedicated bubble did not load M0 and why the verified M0 load in regular Adrenaline showed no XMB. Treat those as distinct symptoms. Keep read-back identity, startup logs and an operator watching the screen for each launch. In a separate setup check, establish a stock frame observation source and a way to align GB1 to the movement/race window. Only then compare paired runs and use native/fallback event counts and visual evidence at matched gameplay phases. Do not infer capture-admission rejection categories from an absent M0 recording. See the [commercial workflow](protocol.md#commercial-gameplay-playbooks).
