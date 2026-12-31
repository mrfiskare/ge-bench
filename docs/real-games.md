# Real games, unattended

`bench.py` can launch a PSP game on the Vita, play to a fixed scene, measure it with stock Adrenaline and with
NativeRes, and get the Vita back after a crash. Nobody has to watch.

> **Status:** works unattended on a real Vita with stock Adrenaline, save states included, and with NativeRes builds
> that have the recorder; see the [first session](commercial-game-benchmarks.md#unattended-stock-session--2026-12-22).
> The restarts after a freeze have only been tested against a simulated Vita.

## How a trial works

1. Adrenaline starts from its own bubble. Game bubbles are not used.
2. The test walks through the XMB to the game, then follows the game's [playbook](../playbooks).
3. Before every button that matters it takes a picture of the screen and compares it with one it was shown earlier.
   An unknown screen gets no input; the trial ends there and keeps the picture.
4. During one 10-second button press it measures. Nothing is sent to the Vita meanwhile.
5. It closes Adrenaline and checks that it is really gone.

A button press can get lost. A checkpoint with `"again": {"target": "down", "from": "main-menu"}` presses the button once
more if the screen of that earlier checkpoint is still there after six seconds. Only use it where a second press is safe.

A menu whose selected line is white can have `"letters": [[left, top, width, height]]` in its checkpoint, in fractions of
the screen. Then only the near-white letters in that region decide, so an animated background or the sharper native text
does not matter, and pictures learned with stock Adrenaline stay valid. With several regions each has to match, for
example the heading and the selected entry. 75% of the letters' points have to be the same. In the pictures stored so
far, the right screens had 83% or more, natively drawn ones included, and others at most 51%.

The playbooks for God of War and Need for Speed have run on a Vita. Those for Daxter and Medal of Honor: Heroes follow
timed routes from their owner and have not run yet. Medal of Honor's stick is held for ten seconds, not five, because the
measurement needs it. A battle can start differently each time, so learn its start by a fixed part of the HUD (`region`).

The eyes are `gebench_guard.suprx`, a small plugin from `device/guard` that loads next to Adrenaline. It works the
same with and without NativeRes and hooks nothing.

**Save states.** The first run of a game in a setup goes through the menus and has Adrenaline save a state just before
the measured scene. The next runs load it from the XMB. A state contains the PSP half of NativeRes, so every setup
gets its own. Working states stay on the Vita, so later sessions skip the menus as well; a new plugin build or a changed
playbook replaces them. Builds whose PSP half is the same file can share one: see `psp_side`. Only free slots from 90 to 99 are used. If a load fails, that run is reported as failed, the
state is deleted and the next run takes the menus. `games-restore --savestates` deletes the kept ones. `"savestates": false` turns this off.

## Prepare

Build once with `python tools/bench.py build`. Then write `local/games.json`, which Git ignores:

```json
{
  "auto_restart": false,
  "profiles": {
    "stock": {},
    "v0.4.0": {"plugin": "C:/builds/v040/on-adrenaline-native-res.suprx", "recorder": true},
    "fork": {"plugin": "C:/builds/fork/on-adrenaline-native-res.suprx", "recorder": true}
  },
  "games": {"chains-of-olympus": {}, "underground-rivals": {}}
}
```

- `recorder` says that the plugin was built with the recorder patch, as `scripts/ge-build-milestone.py` in the fork
  does. Without it there are no native and fallback counts, only the picture rate. The published v0.4.0 file also
  asks a question at the first game start, which would stop the test; the recorder build does not.
- `"frames": true` is for a fork build with `--ge-oracle`, which records some captured frames. After the trial they are
  moved to its `frames` directory on the PC. They hold game memory: never commit or upload them. Such a build is slow.
- `"psp_side": "C:/builds/fork/on-nativeres.prx"` in a profile names the PSP half inside its plugin. Profiles with the same
  file then start from the same save state, in later sessions too, so they are measured in the same scene. A race with random
  opponents is comparable only this way. Stock Adrenaline cannot load such a state. A state for an older PSP half stays on the
  Vita until `games-restore --savestates`.
- `"still_s": 20` in a game adds a second measurement without any input, after the button press: `still` in `result.json`.
- `auto_restart` allows the test to restart the Vita by itself when Adrenaline hangs. Leave it off unless the custom
  firmware survives a restart (Enso). When it is off, the test stops and asks for a person instead.
- A game can have `"launch": "helper"` with a `path` such as `ms0:/PSP/GAME/NAME/EBOOT.PBP` to use ge-vita-companion's
  `psp-launch` instead of the XMB. That failed for both games
  [in December 2026](commercial-game-benchmarks.md), so the XMB is the default.
- The guard can film: the request `TOKEN film` keeps up to 70 new pictures at 160×90 within 8 seconds, each with its time
  and the address of its buffer, in `ux0:data/ge-bench-guard/film`. It finds pictures that are shown for a frame or two.
- `"look_s": 150` in a game is for judging a new build. The test keeps a full picture at every checkpoint, and after the
  measured button press it stays in the scene for that many seconds with a picture about every 15 seconds, without more
  input. Checkpoints wait at least five minutes, for builds that draw one frame a second. An invalid measurement is
  reported only after the look. Make sure that standing still there is safe.
  An unknown screen gets no input here either, but the test stays there for the same time and keeps pictures and the log.
  A checkpoint with `"anyway": true` is passed after 90 seconds without being recognized, and the outcome is then
  `unrecognized`. Only use it where the next input can do no harm on any screen that may be showing, such as Circle or the
  stick, never before a button that confirms.
- `route` replaces the way through the XMB; `XMB_ROUTE` in `tools/games.py` shows the format.

Then show the test each screen once:

```sh
python tools/bench.py games-learn chains-of-olympus
```

It saves a picture, names the file and waits for an answer file next to it. `{"result": "pass"}` means this is the
screen, `next` presses the button once more, `wait` takes another picture, and `fail` stops. Where screens differ only
in a highlighted line, or have a moving background, add `"region": [left, top, width, height]` in fractions of the
screen. The test refuses a picture that it could confuse with another screen of the same game; if both really are the same screen, name the other one in `"same_as": ["xmb/game-column"]`. An AI agent can do
this by looking at the pictures. They stay in `local/references/`. If a screen looks different with NativeRes, repeat
with `--profile fork`; a screen can have several pictures.

## Run

```sh
python tools/bench.py games-check                                # what is still missing
python tools/bench.py launch-test --profile stock --runs 5       # how reliably do the games start
python tools/bench.py games --runs 3                             # measure every game in every setup
```

Try each NativeRes build with `launch-test --profile NAME --runs 1` before measuring it, and leave v0.4.0 for last. A
recorder build of the same commit once stopped at a black screen before the XMB and
[needed a hard reset](commercial-game-benchmarks.md#m31--assisted-pilot-and-m0-deployment); whether the recorder was
the cause is unknown. If it happens again, measure with `--profile stock --profile fork`, and use the published
v0.4.0 file without `recorder` to see by picture whether it draws natively.

`games` writes `report.md` into its run directory, with every failed trial counted:

| Column | Meaning |
|---|---|
| Picture changes/s | How often the displayed picture changed, sampled at each vblank in the same way in every setup. This is the number to compare with stock |
| Slowest 5% of intervals | The 95th percentile of the time between two changes |
| `age_ms` in `result.json` | How old a native picture is when it first shows, from the game's flip to the plugin's display call. The latency that NativeRes adds; button to screen is not measured, and stock Adrenaline has no such number |
| Native / repeated / fallback | What the recorder saw NativeRes display during the 5-second window |
| Frames not taken, with reasons | The fork's own totals since the game started, if the build logs them |

Each trial's directory holds a screenshot, the timeline, the recording and NativeRes's log. A screenshot is needed to
judge whether a native picture is also right. The guard copies a picture again if the screen changed to another buffer
meanwhile; `picture-replaced-while-copied` in the timeline means that this never worked, so the picture may be torn
although the screen was not. All of it stays in `local/`.

| Outcome | What was seen |
|---|---|
| `passed` | The whole route, and a valid measurement |
| `launch-error` | Adrenaline did not start, or the guard in it did not |
| `not-measured` | The game reached the scene, but the numbers are missing or not valid; `error` says why |
| `not-native` | The game ran, but the plugin showed none of its own pictures in the measured scene |
| `unrecognized` | With `look_s`: went on past a screen it did not know; `unrecognized` in `result.json` names it |
| `blank-screen`, `wrong-screen` | Still running, but showing something else; see `failure.png` |
| `adrenaline-stopped` | It started and then stopped responding, but the Vita still answers |
| `console-frozen` | The Vita itself stopped answering |
| `did-not-close` | Measured, but Adrenaline had to be closed by a restart |
| `plugin-missing` | NativeRes left no log, so the trial says nothing about it |
| `skipped` | Not tried after two freezes of the same game in the same setup |

## When something hangs

Every wait has a limit. The test first closes Adrenaline, then restarts the Vita from the PC, and if the network is
gone the guard restarts it when it has not heard from the PC for two minutes. Both restarts need `auto_restart`.
If the whole system hangs, nothing but the power button helps: the command exits with code 4 and says so. Hold the
button, start the Vita again and repeat the command. It continues after the failed trial.

During a session the Vita holds a marked block in `ur0:tai/config.txt`, the guard, the plugin being tested and up to
ten save states. All of it is removed at the end except working save states, and only that: lines that others add meanwhile stay.
`games-restore` does the same after a session you do not want to continue. Game files and saved games are not touched.
