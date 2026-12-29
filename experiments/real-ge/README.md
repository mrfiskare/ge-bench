# Drawing at 960x544 with the PSP's own graphics engine

A prototype for pictures only. `ppsspp-hires-prototype.patch` applies to PPSSPP at the commit in `ppsspp-commit.txt`
and adds `GPU/Software/hires.c`, which rewrites display lists so that the graphics engine draws 960x544 itself, and
`HwStats.cpp`, which counts what a frame costs. It assumes 4 MB of video memory; the Vita most likely has 2 MB.

The scripts replay the public recordings of `hrydgard/ppsspp-framedumps` with PPSSPP's software renderer. Their paths
are those of the machine they were written on. `run.py` makes the plain pictures and costs, `hi.py` the large ones,
`tab.py` compares, `sum.py` and `cost2mb.py` estimate frame times from speeds published for a real PSP. Nothing here
has run on a Vita.

`passes.py` counts the render passes that a renderer for the large picture could leave to the PSP's own chip, which
draws every frame at 480x272 anyway: those whose pictures the game does not show about as large as they were drawn.

## The probe on a Vita, 29 December 2026

One run of `device/geprobe` as of 6d64e3b. It crashed Adrenaline (C1-2858-3) in the first mirror test, at place 0x04200000.
Whether the access to that place or something before it in the test caused this is not known, so don't run the probe
again without a new decision. The size of the video memory and the 4 MB switch stay unproven: `edram=200000` is
only the size set at that moment, which is also what a PSP with 4 MB starts with.

- `DRAWS 4000 us=692980` is invalid. The probe wrote the list over its own vertices, so each draw covered about 125,000
  of the 130,560 pixels of the screen. At the measured fill rate that explains 210 us per draw, 173 were measured. This
  is fixed in `main.c`; the fixed version has only run in PPSSPP, and the cost of a draw is still unmeasured.
- Copies of 1 MB: 470 MB/s, against the 400 assumed by `cost2mb.py`.
- Flat fill at 960x544: 3.1 ns per pixel, against 1.95 assumed; at 480x272 1.7. Large textures in main memory are
  cheaper than assumed (32 bit at 480x272: 10 ns per pixel, about 35 assumed). Vertices: 32 ns, 30 assumed.
- With the measured copy speed and flat fill rate the estimate for 960x544 in 2 MB goes from a median of 23 ms to
  28, and from 69% to 61% of 949 frames under 33.3 ms. The cheaper textures are not in that figure, so it may be too high.
