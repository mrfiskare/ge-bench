// SPDX-License-Identifier: GPL-3.0-or-later
// Runs the unmodified device/scene/main.c on a simulated PSP clock and checks what the LCD would
// show. The LCD reads the displayed buffer line by line during each refresh, so a scene that draws
// into that buffer shows half-drawn frames, in every build including stock Adrenaline.
//
// The model: a refresh starts with 14 lines of vertical blank and then reads lines 0 to 271.
// SETBUF_IMMEDIATE changes the buffer at once, SETBUF_NEXTFRAME at the start of the next blank.
// Drawing takes the time measured on a Vita, split evenly between the cubes. It says nothing about
// what a GPU or Adrenaline does with the picture afterwards.
//
// Built with -DFORCE_NEXTFRAME it shows the fault the scenes had until they flipped at once.
//
// Usage: scanout SCENE DRAW_US. Prints one line and exits with 1 if a visible cube was missing.
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define main scene_main
#include "../../device/scene/main.c"
#undef main

enum { LINES = 286, BLANK = 14, WARMUP = 4, FRAMES = 720, MAX_CUBES = 64 };
static const double REFRESH_US = 1001000.0 / 60;

static const char *scene_name;
static double now, cube_us, y_at, z_at;
static unsigned vcount, next_line, frames;
static int shown = -1, latched = -1, drawing;
static struct { int drawn, line[MAX_CUBES]; } buffers[2];
static int cubes, worst;
static unsigned incomplete, checked, flagged_vcount = ~0u;
static char example[160];

static int buffer_of(const void *address) {
    return ((uintptr_t)address & 0x1fffff) == FRAME_BYTES;
}

static void finish(void) {
    double seconds = now / 1e6;
    printf("scene=%s fps=%.2f refreshes=%u incomplete=%u most_missing=%d%s\n", scene_name, frames / seconds,
           checked, incomplete, worst, example);
    exit(incomplete != 0);
}

// The LCD reaches one line: every cube centred on it must have been drawn.
static void scan(int line) {
    if (shown < 0 || frames < WARMUP) return;
    int missing = 0, first = -1;
    for (int i = buffers[shown].drawn; i < cubes; i++)
        if (buffers[shown].line[i] == line) {
            if (first < 0) first = i;
            missing++;
        }
    if (!missing) return;
    if (flagged_vcount != vcount) {
        flagged_vcount = vcount;
        incomplete++;
    }
    if (missing > worst) {
        worst = missing;
        snprintf(example, sizeof(example), " line=%d drawn=%d of=%d", line, buffers[shown].drawn, cubes);
    }
}

static void advance(double us) {
    double end = now + us;
    for (;;) {
        double at = vcount * REFRESH_US + next_line * REFRESH_US / LINES;
        if (at > end) break;
        now = at;
        if (next_line >= BLANK) scan(next_line - BLANK);
        if (++next_line == LINES) {
            next_line = 0;
            vcount++;
            if (frames >= WARMUP) checked++;
            if (latched >= 0) shown = latched;
            latched = -1;
        }
    }
    now = end;
}

int sceIoOpen(const char *path, int flags, int mode) {
    (void)mode;
    return flags == PSP_O_RDONLY && strstr(path, "scene.txt") ? 1 : -1;
}
int sceIoRead(int fd, void *data, int size) {
    (void)fd;
    int n = (int)strlen(scene_name);
    if (n > size) n = size;
    memcpy(data, scene_name, (size_t)n);
    return n;
}
void sceKernelExitGame(void) {
    fprintf(stderr, "unknown scene %s\n", scene_name);
    exit(2);
}
int sceKernelPowerTick(int type) { return type; }
unsigned sceDisplayGetVcount(void) { return vcount; }
unsigned sceKernelGetSystemTimeLow(void) { return (unsigned)now; }
int sceDisplayWaitVblankStart(void) {
    unsigned before = vcount;
    while (vcount == before) advance(1);
    return 0;
}
int sceDisplaySetFrameBuf(void *address, int stride, int format, int sync) {
    (void)stride;
    (void)format;
#ifdef FORCE_NEXTFRAME
    sync = PSP_DISPLAY_SETBUF_NEXTFRAME;
#endif
    if (sync == PSP_DISPLAY_SETBUF_IMMEDIATE) {
        shown = buffer_of(address);
        latched = -1;
    } else
        latched = buffer_of(address);
    if (++frames == FRAMES) finish();
    return 0;
}
void sceGuDrawBufferList(int format, void *address, int stride) {
    (void)format;
    (void)stride;
    drawing = buffer_of(address);
}
void sceGuClear(int what) {
    (void)what;
    buffers[drawing].drawn = 0;
}
void sceGumTranslate(const ScePspFVector3 *at) {
    y_at = at->y;
    z_at = at->z;
}
void sceGumDrawArray(int primitive, int type, int count, const void *indices, const void *vertices) {
    (void)primitive, (void)type, (void)count, (void)indices, (void)vertices;
    int i = buffers[drawing].drawn;
    // The scene's 60 degree projection onto 272 lines.
    buffers[drawing].line[i] = (int)lround(136 + 136 / tan(GU_PI / 6) * y_at / z_at);
    advance(cube_us);
    buffers[drawing].drawn = i + 1;
}

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    scene_name = argv[1];
    cubes = strcmp(scene_name, "heavy") ? 16 : 64;
    cube_us = atof(argv[2]) / cubes;
    if (!(cube_us > 0)) return 2;
    return scene_main();
}
