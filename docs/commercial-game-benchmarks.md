# Commercial PSP games on a physical Vita — 2026-12-21

## Unattended stock session — 2026-12-22

`tools/bench.py` ran both games without a person, on stock Adrenaline 8.0.2 and firmware 3.65, through the XMB. See
[real-games.md](real-games.md) for the method. NativeRes was not installed.

- **Launches:** Adrenaline started 20 times out of 20 through its own bubble. In the launch test each game reached its
  first screen 5 times out of 5. There was no freeze and no restart. This cannot rule out a rare failure.
- **Save states:** loading one from the XMB worked once for each game and led to the same scene.

| Game | Start | Trial | Picture changes/s, 5 s of a 10 s press |
|---|---|---:|---:|
| God of War: Chains of Olympus | menus | 145 s | 35.29 |
| God of War: Chains of Olympus | save state | 63 s | 35.40 |
| Need for Speed: Underground Rivals | menus | 277 s | 30.07 |
| Need for Speed: Underground Rivals | save state | 67 s | 29.97 |

The displayed picture is one 480×272 buffer that the emulator overwrites while it is sampled, so most pictures change
over two vblanks. The counter keeps 17 rows apart and counts the busiest one; counting any change gave 59.94/s.
God of War is about 8% above the M3.2 value below. That trial used a PSP-side counter over the full 10 seconds, so
the two are not directly comparable.

## M3.2 — measured stock gameplay on Adrenaline 8.0.2

One valid assisted stock trial per game, launched manually from regular Adrenaline after direct-launch failures. The same save and Max Spec Trial Race were confirmed on screen; the owner verified movement and release. No NativeRes renderer was installed. NFS exited successfully via the PSP quit-to-XMB menu, followed by closing the Vita LiveArea card.

| Game and input | Held window | PSP vblank samples | Changed / same sampled pictures | Sampled picture changes/s | Change interval p50 / p95 / p99 | Sampler work mean / max |
|---|---:|---:|---:|---:|---:|---:|
| God of War — Down, same save | 10.059911 s | 603 | 328 / 274 | **32.60** | 33.347 / 50.077 / 100.503 ms | 93.24 / 1099 µs |
| NFS Underground Rivals — Cross, agreed race | 10.044696 s | 602 | 298 / 303 | **29.67** | 33.366 / 33.877 / 34.628 ms | 80.56 / 1398 µs |

One trial per row is the initial reference. The PSP vblank sample rates were 59.94 and 59.93/s. The reported work is PSP-clock time from vblank wake through controller check and sample completion (about 0.56% and 0.48% of the respective windows in aggregate). It includes scheduler interruptions; this is not an instrumented/uninstrumented A/B overhead test. Sparse output sampling can miss changes outside the grid or count updates within a picture; these values are not simulation FPS, submission counts, or Vita panel cadence. Native rendering, presentation and fallback are outside this stock recorder's scope. No further stock repetitions were collected.

**Direct-launch findings.** The paths resolved to installed PSP EBOOT packages. The first God of War test reached the VSH helper but its digital loadexec form returned `0x80020001`. The VitaXMB-style EBOOT call reached the expected game boot context but the device returned to XMB before the owner saw gameplay. The helper now waits for a persistent game context to avoid accepting that early transition. The subsequent NFS attempt returned Vita error `C1-2585-3` starting regular Adrenaline and produced no PSP acknowledgement. Neither launch is verified for gameplay. Cleanup restored the PSP plugin list; the full checked plugin-config snapshot matched and no temporary files remained.

**Original NativeRes reference.** The owner previously used an official upstream release; the exact version is unknown. The M0 source has the same code as upstream `v0.4.0` (the additional changes at `0ace4bec` were documentation and ignore rules), but the M3.1 recorder-on binary is not the published release. For M3.2, the unmodified upstream `v0.4.0` SUPRX was downloaded and read back with digest `c610649531adf17c390cbca63cd6ee154d0518d1f6dc2f8c7152b8ec6ee502e0`. Its release notes report NFS race support and slow God of War; these are upstream observations, not measurements on this Vita.

After the documented normal reboot, regular Adrenaline reached the XMB and NFS reached the race. The startup log confirmed the official Vita plugin, hook installation, PSP PRX self-install and `PSP side running, a game started`. It also warned that the NativeRes Settings entry was not installed. The owner saw PSP-looking output and no native rendering was confirmed. A restart with the documented `gamefps=1` diagnostic option black-screened before XMB, with Vita initialization but no PSP game-start marker; no overlay values were collected. This does not isolate the cause to the diagnostic option, recorder instrumentation, or renderer. The official files were removed, the device rebooted, original configurations matched byte-for-byte, and the owner confirmed stock Adrenaline reached the XMB. A working original native-rendering performance baseline remains unverified.

## M3.1 — assisted pilot and M0 deployment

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
