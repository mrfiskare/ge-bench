# Agent guide

ge-bench measures the projects of this ecosystem on a PC, in Vita3K and on a physical Vita. Generated-scene
measurement is unattended; [commercial playbooks](docs/protocol.md#commercial-gameplay-playbooks) can use supervised checkpoints.

## Measuring

```sh
python tools/bench.py doctor       # "can_run" says which commands work here
python tools/bench.py build        # once, and after changes in device/ or patches/
python tools/bench.py gxm --rebuild          # ge-gxm suite on the Vita and in Vita3K
python tools/bench.py live --scene heavy     # NativeRes on the Vita
python tools/bench.py overhead               # stock Adrenaline against NativeRes
python tools/bench.py games-check            # what is missing before real games can run unattended
python tools/bench.py games                  # real games, stock against NativeRes; see docs/real-games.md
python tools/bench.py compare BEFORE AFTER   # run names, as in "run" of a result or from "runs"
```

Standard output is one JSON object with `ok`, `exit_code`, `command` and, after a failure, `error`. Progress goes to
standard error.

| Exit code | Meaning | What to do |
|---|---|---|
| 0 | Success, or no regression | |
| 1 | Failure, or `"regressed": true` | Read `error`; for a regression read `regressions` and `report` |
| 2 | Wrong usage | |
| 3 | Timeout | Run `doctor`, then try once more |
| 4 | A target is not available | Report that part as **not run**: neither a pass nor a fail. Other platforms in the result are valid |
| 5 | Another measurement is running | Wait for it and try again |

To judge a change: measure, protect that run with `keep`, make the change, measure again, `compare`.

- `gxm` takes about 8 minutes on both targets, `live` 2 per scene and `overhead` 10. Run them in the background with
  a timeout well above that, and leave the computer idle: other work disturbs the times.
- Use both targets for correctness, and the Vita for speed. Vita3K times only reveal large changes.
- One run of a build is not evidence of a small change. Repeat with `--runs`.
- Do not wake or unlock the Vita, read its firmware or clocks, or clean up after a killed session yourself. The
  commands do all of that. Never edit the Vita's taiHEN config by hand.
- `games` and `launch-test` exit with 4 and `"continues": true` when the Vita froze and only the power button helps.
  Ask for that, then run the same command again. `games-restore` gives up and cleans the Vita.
- If the Vita stays unreachable, say that it may need to be switched on. That is the only thing left to a person.
- Old results are deleted after each measurement, except the newest 10 of each kind and those marked with `keep`.
- `local/` and `target/` are ignored by Git. Never commit logs, addresses or personal paths.

[docs/adapters.md](docs/adapters.md) is the file format for new producers, and
[docs/protocol.md](docs/protocol.md) explains what is measured and what a session changes on the console.

## Vita3K

- Use only the official Vita3K build pinned in [ge-gxm's `tools/vita3k.py`](https://github.com/mrfiskare/ge-gxm/blob/master/tools/vita3k.py) (build 4691,
  `8041ef142`). That script downloads and verifies it. Never use another Vita3K found on the machine, modified or
  not: results are only comparable between runs of the same build, and contributors can only repeat those from an
  official one. `bench.py` follows this by itself.
- Report host, Vita3K and physical-Vita results separately, and name the Vita3K build.
- To move to a newer Vita3K, change the pin in ge-gxm and measure its documented results again. Do not do it in passing.

## Changing this repository

- Run `python3 tools/verify-software.py`; with changes in `patches/` also pass `--native target/audit-native --targets`.
- Tests and CI must not need a Vita, Vita3K or the SDKs.
- Record device results in `docs/verification.md` only after running them.
