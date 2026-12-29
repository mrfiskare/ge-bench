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
